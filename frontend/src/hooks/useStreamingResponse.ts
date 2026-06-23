// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState, useRef, useEffect, useCallback } from 'react';
import toast from 'react-hot-toast';
import i18n from '../i18n';
import { messageForHttpStatus, parseFastApiDetail } from '../toast';
import type { EntityRef } from '../types/types';
import { API_BASE } from '../api';
import { getSelectedModel } from '../services/selectedModel';
import { loadAppConfig } from '../services/appConfig';
import { getThinkingEnabled } from '../services/thinkingEnabled';
import {
  cachePartitionKey,
  deleteTurn,
  getTurnsForEntity,
  subscribeTurnCacheMutations,
  upsertTurns,
  type TurnCacheEntity,
  type TurnCacheKey,
} from '../services/llmTurnCache';

export type Turn = {
  id: string;
  promptType: string;
  promptLabel: string;
  // Non-empty trimmed topic from the run request; shown in the output header when set.
  topic?: string;
  text: string;
  summaryText: string;
  // Reasoning-model chain-of-thought, streamed separately when the thinking switch is on.
  // Shown in a collapsible panel; empty when thinking is disabled or the model is non-reasoning.
  thinking?: string;
  phase: 'full' | 'summary';
  isStreaming: boolean;
  errored?: boolean;
  // Populated from the backend's `debug` SSE frame when PIPELINE_DEBUG is on.
  // Kept per-turn (not per-hook) so every response in the history carries its own
  // retrieval diagnostics independently.
  debug?: Record<string, unknown> | null;
  // Populated from the backend's `sources` SSE frame, sent before tokens. Holds the
  // numbered list of retrieved documents so the references box can render reliably
  // even when the LLM forgets to append a trailing **Sources** block.
  sources?: BackendSource[] | null;
  // Ranked people from `entity_mentions` SSE (e.g. external partners) for name linkification.
  entityMentions?: EntityRef[] | null;
};

export type BackendSource = {
  n: number;
  title: string | null;
  doi?: string | null;
  year?: number | null;
};

/**
 * Normalize backend `entity_mentions` SSE rows into typed `EntityRef` objects.
 *
 * Rows missing `id`, `label`, or a recognized `type` are silently dropped so
 * the output is always a clean array ready for linkification.
 *
 * @param raw - Untyped value from `JSON.parse(payload).entity_mentions`.
 * @returns Array of valid `EntityRef` objects; empty when none pass validation.
 */
function parseEntityMentionsPayload(raw: unknown): EntityRef[] {
  if (!Array.isArray(raw)) return [];
  const out: EntityRef[] = [];
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue;
    const o = item as Record<string, unknown>;
    const id = o.id;
    const type = o.type;
    const label = o.label;
    if (typeof id !== 'string' || typeof label !== 'string') continue;
    if (type !== 'person' && type !== 'organization') continue;
    out.push({ id, type, label });
  }
  return out;
}

/**
 * Shared SSE stream reader for `/pipeline` streaming endpoints.
 *
 * POSTs `body` to `url` and reads the response as a newline-delimited SSE
 * stream. Each `data: <json>` line is dispatched to the appropriate callback
 * based on its payload shape. `data: [DONE]` closes the stream normally.
 *
 * Never rethrows — all failure paths call `onError` then `onComplete` so the
 * caller always receives a clean terminal signal, including on abort.
 *
 * @param url - Pipeline endpoint URL (e.g. `/api/pipeline/laymanSummary`).
 * @param body - JSON request body sent as the POST payload.
 * @param onChunk - Called with each `token` string as it arrives.
 * @param onComplete - Called once when the stream ends (success, error, or abort).
 * @param onError - Called with a human-readable message on HTTP or stream errors.
 * @param onDebug - Optional; called with the `debug` frame payload when present.
 * @param abortSignal - Optional signal to cancel the fetch mid-stream.
 * @param onPhaseChange - Optional; called when a `phase_change` frame arrives (phase 2 start).
 * @param onFirstToken - Optional; called with the client-side TFFT in milliseconds.
 * @param onSources - Optional; called with the `sources` frame payload.
 * @param onEntityMentions - Optional; called with validated entity mention rows.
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
  onSources?: (sources: BackendSource[]) => void,
  onEntityMentions?: (mentions: EntityRef[]) => void,
  onThinking?: (chunk: string) => void,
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
      // HTTP failure before SSE starts: parse FastAPI JSON `detail` when present.
      if (!resp.ok) {
        let detail: string | undefined;
        const ct = resp.headers.get('content-type');
        if (ct?.includes('application/json')) {
          try {
            const data: unknown = await resp.json();
            detail = parseFastApiDetail(data);
          } catch {
            /* ignore non-JSON error bodies */
          }
        }
        onError(messageForHttpStatus(resp.status, detail));
      } else {
        onError(i18n.t('errors.generationFailed'));
      }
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
          // Structured publication list for the references box (sent before token stream).
          if (data.sources && onSources) { onSources(data.sources as BackendSource[]); continue; }
          // Ranked people/orgs from the backend for linkifying names in the streamed answer.
          if (data.entity_mentions && onEntityMentions) {
            onEntityMentions(parseEntityMentionsPayload(data.entity_mentions));
            continue;
          }
          if (data.error) { onError(String(data.error)); break; }
          // Reasoning frames arrive before the answer; route them to the thinking panel.
          if (data.thinking && onThinking) { onThinking(String(data.thinking)); continue; }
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
    onError(
      error instanceof Error ? error.message : i18n.t('errors.unknown'),
    );
    onComplete();
  }
};

/**
 * Manages streaming generation turns for the right-panel pipeline UI.
 *
 * @param entity Active entity context for prompt generation; changing it resets
 * turn history and aborts any in-flight stream.
 * @returns Turn list, generating flag, pipeline/stop handlers, and helpers to remove or restore turns.
 */
export function useStreamingResponse(entity: EntityRef | null) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const abortControllerRef = useRef<AbortController | null>(null);
  const hydrateRunRef = useRef(0);
  const isHydratingRef = useRef(false);
  const writeTimeoutRef = useRef<number | null>(null);
  const cacheKeyRef = useRef<string | null>(null);
  const previousTurnsRef = useRef<Turn[]>([]);
  const pendingWriteRef = useRef<{
    turns: Turn[];
    cacheKey: TurnCacheKey;
    partitionKey: string;
  } | null>(null);
  const persistQueueRef = useRef<Promise<void>>(Promise.resolve());
  const isGeneratingRef = useRef(false);

  const isGenerating = turns.length > 0 && turns[turns.length - 1].isStreaming;
  const entityId = entity?.id ?? null;
  const entityType = entity?.type ?? null;

  useEffect(() => {
    isGeneratingRef.current = isGenerating;
  }, [isGenerating]);

  const currentPartitionKey =
    entityId && entityType
      ? cachePartitionKey({ entity: { id: entityId, type: entityType }, language: i18n.language })
      : null;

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

  const appendThinking = useCallback((turnId: string, chunk: string) => {
    setTurns((prev) =>
      prev.map((turn) =>
        turn.id === turnId ? { ...turn, thinking: (turn.thinking ?? '') + chunk } : turn,
      ),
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

  // Attach the backend's `sources` SSE frame so the references box can render the
  // numbered list of retrieved documents independently of whether the LLM emits a
  // trailing **Sources** block.
  const attachSources = useCallback((turnId: string, sources: BackendSource[]) => {
    setTurns((prev) =>
      prev.map((turn) => (turn.id === turnId ? { ...turn, sources } : turn)),
    );
  }, []);

  // Ranked people ids/names from the pipeline (before tokens) so names in the answer
  // can become in-app links without waiting for `/connections/highlights`.
  const attachEntityMentions = useCallback((turnId: string, mentions: EntityRef[]) => {
    setTurns((prev) =>
      prev.map((turn) => (turn.id === turnId ? { ...turn, entityMentions: mentions } : turn)),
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

  const enqueuePersist = useCallback((operation: () => Promise<void>) => {
    persistQueueRef.current = persistQueueRef.current
      .then(operation)
      .catch((error) => {
        console.warn('Failed to persist AI turn cache update.', error);
      });
    return persistQueueRef.current;
  }, []);

  const flushWrites = useCallback((turnList: Turn[], key: TurnCacheKey) => {
    void enqueuePersist(async () => {
      await upsertTurns(key, turnList);
    });
  }, [enqueuePersist]);

  const flushPendingWrites = useCallback(() => {
    if (writeTimeoutRef.current === null) return;
    window.clearTimeout(writeTimeoutRef.current);
    writeTimeoutRef.current = null;
    const pending = pendingWriteRef.current;
    if (!pending) return;
    if (cacheKeyRef.current !== pending.partitionKey) return;
    flushWrites(pending.turns, pending.cacheKey);
    pendingWriteRef.current = null;
  }, [flushWrites]);

  // When switching entities, restore cached history for the selected entity.
  useEffect(() => {
    isHydratingRef.current = true;
    flushPendingWrites();
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    cacheKeyRef.current = currentPartitionKey;
    previousTurnsRef.current = [];

    if (!entityId || !entityType) {
      queueMicrotask(() => {
        if (cacheKeyRef.current === null) {
          setTurns([]);
          isHydratingRef.current = false;
        }
      });
      return;
    }

    const cacheEntity: TurnCacheEntity = { id: entityId, type: entityType };
    const turnCacheKey: TurnCacheKey = { entity: cacheEntity, language: i18n.language };
    const runId = ++hydrateRunRef.current;
    queueMicrotask(() => {
      setTurns([]);
    });
    void getTurnsForEntity(turnCacheKey)
      .then((cachedTurns) => {
        if (hydrateRunRef.current !== runId) return;
        // Merge cached history with any turns that started streaming while IndexedDB
        // was still loading. Otherwise a fast "Run" (e.g. NWO CV right after opening a
        // person) gets overwritten by `setTurns(cached)` and chunks append to a turn id
        // that is no longer in state — the UI stays empty with no error.
        setTurns((prev) => {
          const inflight = prev.filter((turn) => turn.isStreaming);
          if (inflight.length === 0) {
            previousTurnsRef.current = cachedTurns;
            return cachedTurns;
          }
          const cachedIds = new Set(cachedTurns.map((t) => t.id));
          const merged = [...cachedTurns, ...inflight.filter((t) => !cachedIds.has(t.id))];
          previousTurnsRef.current = merged;
          return merged;
        });
        isHydratingRef.current = false;
      })
      .catch(() => {
        if (hydrateRunRef.current !== runId) return;
        isHydratingRef.current = false;
      });
  }, [entityId, entityType, i18n.language, currentPartitionKey, flushPendingWrites]);

  useEffect(() => {
    if (!entityId || !entityType || !currentPartitionKey || isHydratingRef.current) {
      previousTurnsRef.current = turns;
      return;
    }

    if (cacheKeyRef.current !== currentPartitionKey) {
      previousTurnsRef.current = turns;
      return;
    }

    const cacheEntity: TurnCacheEntity = { id: entityId, type: entityType };
    const turnCacheKey: TurnCacheKey = { entity: cacheEntity, language: i18n.language };
    const previousById = new Map(previousTurnsRef.current.map((turn) => [turn.id, turn]));
    const nextIds = new Set(turns.map((turn) => turn.id));
    const removedTurns = previousTurnsRef.current.filter((previousTurn) => !nextIds.has(previousTurn.id));
    for (const removedTurn of removedTurns) {
      void enqueuePersist(() => deleteTurn(turnCacheKey, removedTurn.id));
    }

    const changedTurns = turns.filter((turn) => {
      const previous = previousById.get(turn.id);
      if (!previous) return true;
      const debugChanged =
        JSON.stringify(previous.debug ?? null) !== JSON.stringify(turn.debug ?? null);
      const entityMentionsChanged =
        JSON.stringify(previous.entityMentions ?? null) !== JSON.stringify(turn.entityMentions ?? null);
      const sourcesChanged =
        JSON.stringify(previous.sources ?? null) !== JSON.stringify(turn.sources ?? null);
      return (
        previous.promptType !== turn.promptType ||
        previous.promptLabel !== turn.promptLabel ||
        previous.topic !== turn.topic ||
        previous.text !== turn.text ||
        previous.summaryText !== turn.summaryText ||
        previous.phase !== turn.phase ||
        previous.isStreaming !== turn.isStreaming ||
        previous.errored !== turn.errored ||
        debugChanged ||
        entityMentionsChanged ||
        sourcesChanged
      );
    });

    if (writeTimeoutRef.current !== null) {
      window.clearTimeout(writeTimeoutRef.current);
    }

    pendingWriteRef.current = {
      turns: changedTurns,
      cacheKey: turnCacheKey,
      partitionKey: currentPartitionKey,
    };
    writeTimeoutRef.current = window.setTimeout(() => {
      const pending = pendingWriteRef.current;
      if (!pending || cacheKeyRef.current !== pending.partitionKey) return;
      if (pending.turns.length > 0) {
        flushWrites(pending.turns, pending.cacheKey);
      }
      pendingWriteRef.current = null;
      writeTimeoutRef.current = null;
    }, 350);

    previousTurnsRef.current = turns;
  }, [turns, entityId, entityType, i18n.language, currentPartitionKey, flushWrites, enqueuePersist]);

  useEffect(
    () => () => {
      flushPendingWrites();
    },
    [flushPendingWrites],
  );

  useEffect(() => {
    let debounceId: number | null = null;
    const unsub = subscribeTurnCacheMutations(({ entityKey, kind }) => {
      if (!entityId || !entityType) return;
      const mine = cachePartitionKey({
        entity: { id: entityId, type: entityType },
        language: i18n.language,
      });
      if (kind === "partition") {
        if (entityKey !== mine) return;
      } else if (entityKey !== "__all__") {
        return;
      }

      const reload = () => {
        if (isGeneratingRef.current || isHydratingRef.current) return;
        const key: TurnCacheKey = {
          entity: { id: entityId, type: entityType },
          language: i18n.language,
        };
        void getTurnsForEntity(key).then((cached) => {
          if (isGeneratingRef.current || isHydratingRef.current) return;
          setTurns(cached);
          previousTurnsRef.current = cached;
        });
      };
      if (debounceId !== null) window.clearTimeout(debounceId);
      debounceId = window.setTimeout(reload, 120);
    });
    return () => {
      unsub();
      if (debounceId !== null) window.clearTimeout(debounceId);
    };
  }, [entityId, entityType, i18n.language]);

  const handlePipeline = useCallback(
    async (
      promptType: string,
      promptLabel: string,
      prompt: string,
      opts?: { publicationYearFrom?: number; publicationYearTo?: number; topic?: string },
    ) => {
      if (isGenerating || !entity) return;

      const turnId =
        typeof crypto !== 'undefined' && 'randomUUID' in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;

      // Same trimming as the modal: only non-empty topics are stored and sent.
      const trimmedTopic = opts?.topic?.trim() || undefined;

      setTurns((prev) => [
        ...prev,
        {
          id: turnId,
          promptType,
          promptLabel,
          topic: trimmedTopic,
          text: '',
          summaryText: '',
          thinking: '',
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
        // Required by the API (PipelineRequest.language): prompts, graph labels, and summary phase.
        language: i18n.language,
      };
      if (opts?.publicationYearFrom != null) body.publication_year_from = opts.publicationYearFrom;
      if (opts?.publicationYearTo != null) body.publication_year_to = opts.publicationYearTo;
      if (trimmedTopic) body.topic = trimmedTopic;
      // Model/thinking overrides are demo-tester controls. Regular installs send
      // neither: the server then uses its configured default model and decides
      // thinking per pipeline (PIPELINE_THINKING). Demo mode sends `think` as an
      // explicit boolean so the toggle's OFF position also overrides the policy.
      const { demo_mode: demoMode } = await loadAppConfig();
      if (demoMode) {
        const selectedModel = getSelectedModel();
        if (selectedModel) body.model = selectedModel;
        body.think = getThinkingEnabled();
      }

      streamSSE(
        `${API_BASE}/pipeline/${promptType}`,
        body,
        (chunk) => appendToTurn(turnId, chunk),
        () => finishTurn(turnId),
        (msg) => {
          toast.error(msg);
          finishTurn(turnId, true);
        },
        (info) => attachDebug(turnId, info),
        controller.signal,
        () => setTurnPhase(turnId, 'summary'),
        (tfftMs) => attachClientTfft(turnId, tfftMs),
        (sources) => attachSources(turnId, sources),
        (mentions) => attachEntityMentions(turnId, mentions),
        (chunk) => appendThinking(turnId, chunk),
      );
    },
    [
      isGenerating,
      entity,
      i18n.language,
      appendToTurn,
      appendThinking,
      attachDebug,
      attachSources,
      attachEntityMentions,
      attachClientTfft,
      finishTurn,
      setTurnPhase,
    ],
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

  const removeTurn = useCallback((turnId: string) => {
    setTurns((prev) => prev.filter((turn) => turn.id !== turnId));
  }, []);

  /** Re-insert a deleted turn after the turn with id `insertAfterId`, or at the start if null. */
  const restoreTurn = useCallback((turn: Turn, insertAfterId: string | null) => {
    setTurns((prev) => {
      if (prev.some((t) => t.id === turn.id)) return prev;
      let insertAt = 0;
      if (insertAfterId) {
        const afterIdx = prev.findIndex((t) => t.id === insertAfterId);
        insertAt = afterIdx === -1 ? prev.length : afterIdx + 1;
      }
      const next = [...prev];
      next.splice(insertAt, 0, turn);
      return next;
    });
  }, []);

  return {
    turns,
    isGenerating,
    handlePipeline,
    handleStop,
    removeTurn,
    restoreTurn,
  };
}
