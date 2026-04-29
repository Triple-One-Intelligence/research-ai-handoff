// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState, useRef, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import type { EntityRef } from '../types/types';

const API_BASE = import.meta.env.VITE_API_URL || '/api';

export type Turn = {
  id: string;
  promptType: string;
  promptLabel: string;
  text: string;
  summaryText: string;
  phase: 'full' | 'summary';
  isStreaming: boolean;
  errored?: boolean;
  // Populated from the backend's `debug` SSE frame when PIPELINE_DEBUG is on.
  // Kept per-turn (not per-hook) so every response in the history carries its own
  // retrieval diagnostics independently.
  debug?: Record<string, unknown> | null;
};

/**
 * Shared SSE stream reader for `/pipeline` streaming endpoints.
 *
 * Assumptions:
 * - The backend streams "SSE-like" lines in the form `data: <json>` (and `data: [DONE]` at the end).
 * - Each parsed payload may contain either `token`, `debug`, `error`, or `phase_change`.
 *
 * This helper never rethrows errors to callers; it reports failures via
 * `onError` and always finishes through `onComplete`, including aborts.
 */
const streamSSE = async (
  url: string,
  body: Record<string, unknown>,
  onChunk: (chunk: string) => void,
  onComplete: () => void,
  onError: (message: string) => void,
  onDebug?: (info: Record<string, unknown>) => void,
  abortSignal?: AbortSignal,
  onPhaseChange?: () => void,
  onFirstToken?: (tfftMs: number) => void,
) => {
  // t0 captured before fetch so TFFT spans DNS + TLS + upload + context build +
  // LLM prefill — the full click-to-first-token latency the user actually feels.
  const t0 = performance.now();
  let firstTokenSeen = false;
  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: abortSignal,
    });

    if (!resp.ok || !resp.body) {
      onError(`${resp.status} ${resp.statusText}`);
      onComplete();
      return;
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buf += decoder.decode(value, { stream: true });
      const lines = buf.split('\n');
      buf = lines.pop() ?? '';
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const payload = line.slice(6);
        if (payload === '[DONE]') break;
        try {
          const data = JSON.parse(payload);
          if (data.debug && onDebug) { onDebug(data.debug); continue; }
          if (data.error) { onError(data.error); break; }
          if (data.phase_change && onPhaseChange) { onPhaseChange(); continue; }
          if (data.token) {
            if (!firstTokenSeen) {
              firstTokenSeen = true;
              onFirstToken?.(performance.now() - t0);
            }
            onChunk(data.token);
          }
        } catch {
          // Skip malformed payload chunks.
        }
      }
    }
    onComplete();
  } catch (error) {
    if (abortSignal?.aborted) {
      onComplete();
      return;
    }
    onError(error instanceof Error ? error.message : 'Unknown error');
    onComplete();
  }
};

/**
 * Manages streaming generation turns for the right-panel pipeline UI.
 *
 * @param entity Active entity context for prompt generation; changing it resets
 * turn history and aborts any in-flight stream.
 * @returns Turn history, stream state, debug payload, and pipeline/stop handlers.
 */
export function useStreamingResponse(entity: EntityRef | null) {
  const { t, i18n } = useTranslation();
  const [turns, setTurns] = useState<Turn[]>([]);
  const abortControllerRef = useRef<AbortController | null>(null);

  const isGenerating = turns.length > 0 && turns[turns.length - 1].isStreaming;

  // Append text to a specific turn, identified by its id.
  const appendToTurn = useCallback((turnId: string, chunk: string) => {
    setTurns((prev) =>
      prev.map((turn) => {
        if (turn.id !== turnId) return turn;
        if (turn.phase === 'summary') {
          return { ...turn, summaryText: turn.summaryText + chunk };
        }
        return { ...turn, text: turn.text + chunk };
      }),
    );
  }, []);

  const setTurnPhase = useCallback((turnId: string, phase: Turn['phase']) => {
    setTurns((prev) =>
      prev.map((turn) => (turn.id === turnId ? { ...turn, phase } : turn)),
    );
  }, []);

  // Attach the backend's `debug` SSE frame to the turn it belongs to, so each
  // response in the history keeps its own diagnostics independently.
  const attachDebug = useCallback((turnId: string, info: Record<string, unknown>) => {
    setTurns((prev) =>
      prev.map((turn) => (turn.id === turnId ? { ...turn, debug: info } : turn)),
    );
  }, []);

  // Stamp the client-measured time-to-first-token onto the turn's debug payload. Written
  // into timings.client_tfft_ms so the DebugPanel's Timings section picks it up without
  // needing a dedicated UI slot — it's the only timing measured on the client side.
  const attachClientTfft = useCallback((turnId: string, tfftMs: number) => {
    setTurns((prev) =>
      prev.map((turn) => {
        if (turn.id !== turnId) return turn;
        const existing = (turn.debug ?? {}) as Record<string, unknown>;
        const timings = { ...((existing.timings as Record<string, number> | undefined) ?? {}) };
        timings.client_tfft_ms = Math.round(tfftMs * 10) / 10;
        return { ...turn, debug: { ...existing, timings } };
      }),
    );
  }, []);

  // Mark a specific turn as finished streaming (optionally flagging an error).
  const finishTurn = useCallback((turnId: string, errored = false) => {
    setTurns((prev) =>
      prev.map((turn) =>
        turn.id === turnId
          ? { ...turn, isStreaming: false, errored: errored || turn.errored }
          : turn,
      ),
    );
  }, []);

  // When switching entities, clear the history because it is tied to the previous entity.
  useEffect(() => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setTurns([]);
  }, [entity?.id, entity?.type]);

  const handlePipeline = useCallback(
    (
      promptType: string,
      promptLabel: string,
      prompt: string,
      opts?: { publicationYearFrom?: number; publicationYearTo?: number },
    ) => {
      if (isGenerating || !entity) return;

      const turnId =
        typeof crypto !== 'undefined' && 'randomUUID' in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;

      setTurns((prev) => [
        ...prev,
        {
          id: turnId,
          promptType,
          promptLabel,
          text: '',
          summaryText: '',
          phase: 'full',
          isStreaming: true,
          debug: null,
        },
      ]);

      const controller = new AbortController();
      abortControllerRef.current = controller;

      // Year filter fields are included only when set so the backend can distinguish
      // "no filter" from "filter set to null" on the Pydantic model.
      const body: Record<string, unknown> = {
        prompt,
        entity: {
          id: entity.id,
          type: entity.type,
          label: entity.label,
        },
        language: i18n.language,
      };
      if (opts?.publicationYearFrom != null) body.publication_year_from = opts.publicationYearFrom;
      if (opts?.publicationYearTo != null) body.publication_year_to = opts.publicationYearTo;

      streamSSE(
        `${API_BASE}/pipeline/${promptType}`,
        body,
        (chunk) => appendToTurn(turnId, chunk),
        () => finishTurn(turnId),
        () => {
          toast.error(t('errors.generationFailed'));
          finishTurn(turnId, true);
        },
        (info) => attachDebug(turnId, info),
        controller.signal,
        () => setTurnPhase(turnId, 'summary'),
        (tfftMs) => attachClientTfft(turnId, tfftMs),
      );
    },
    [isGenerating, entity, i18n.language, t, appendToTurn, attachDebug, attachClientTfft, finishTurn, setTurnPhase],
  );

  const handleStop = useCallback(() => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setTurns((prev) =>
      prev.map((turn, idx) =>
        idx === prev.length - 1 && turn.isStreaming ? { ...turn, isStreaming: false } : turn,
      ),
    );
  }, []);

  return {
    turns,
    isGenerating,
    handlePipeline,
    handleStop,
  };
}
