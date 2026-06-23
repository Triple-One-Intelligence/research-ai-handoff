// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useEffect, useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { Link } from 'react-router';
import './AiOutputBox.css';
import { useTranslation } from 'react-i18next';
import type { EntityRef, EntityType } from '../../types/types';
import { extractSources, linkifyCitations, mergeSources, sanitizeModelHtml, sanitizeSourceTitleForDisplay } from './citations';
import type { SourceRef } from './citations';
import type { BackendSource } from '../../hooks/useStreamingResponse';
import { useDemoMode } from '../../services/appConfig';
import { isRealDoi } from '../../services/doi';
import ReferencesBox from './ReferencesBox';

interface AiOutputBoxProps {
  summaryText?: string;
  turnId: string;
  text: string;
  // Reasoning-model chain-of-thought (only when the thinking switch is on); shown collapsed.
  thinking?: string;
  phase?: 'full' | 'summary';
  isGenerating: boolean;
  /** Pipeline id from the run; used for prompt-specific layout classes (e.g. recent publications). */
  promptType?: string;
  promptLabel?: string;
  // When set, the header shows the prompt label plus this topic (run was topic-focused).
  topic?: string;
  errored?: boolean;
  mentionedEntities?: EntityRef[];
  // Numbered list of retrieved documents from the backend's `sources` SSE frame.
  // When present this is the source of truth for the references box; falling back
  // to titles parsed from the LLM's trailing **Sources** block when absent.
  backendSources?: BackendSource[] | null;
  onEntityClick?: (e: React.MouseEvent, entity: EntityRef) => void;
  onDelete?: (turnId: string) => void;
  onStop?: () => void;
}

// Replaces occurrences of entity names in the text with markdown links using
// the custom `entity://` protocol so the ReactMarkdown renderer can highlight them.
function highlightEntitiesInText(text: string, entities: EntityRef[]): string {
  if (entities.length === 0) return text;

  // Process longest names first to prevent partial matches consuming longer names.
  const sorted = [...entities].sort((a, b) => b.label.length - a.label.length);
  const lower = text.toLowerCase();
  const matches: Array<{ start: number; end: number; entity: EntityRef }> = [];

  for (const entity of sorted) {
    if (entity.label.includes(' ')) {
      const nameLower = entity.label.toLowerCase();
      let pos = 0;
      while (pos < lower.length) {
        const idx = lower.indexOf(nameLower, pos);
        if (idx === -1) break;
        const end = idx + entity.label.length;
        if (!matches.some((match) => idx < match.end && end > match.start)) {
          matches.push({ start: idx, end, entity });
        }
        pos = idx + 1;
      }
      continue;
    }

    const escapedLabel = entity.label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const regex = new RegExp(`\\b${escapedLabel}\\b`, 'g');
    let match: RegExpExecArray | null;
    while ((match = regex.exec(text)) !== null) {
      const start = match.index;
      const end = start + entity.label.length;
      if (!matches.some((existing) => start < existing.end && end > existing.start)) {
        matches.push({ start, end, entity });
      }
    }
  }

  if (matches.length === 0) return text;
  matches.sort((a, b) => a.start - b.start);

  let result = '';
  let cursor = 0;
  for (const { start, end, entity } of matches) {
    result += text.slice(cursor, start);
    const original = text.slice(start, end);
    const encodedId = encodeURIComponent(entity.id);
    const encodedLabel = encodeURIComponent(entity.label);
    result += `[${original.replace(/[[\]()]/g, '\\$&')}](entity://${entity.type}/${encodedId}/${encodedLabel})`;
    cursor = end;
  }
  result += text.slice(cursor);
  return result;
}

// Clicking an inline citation asks the turn's ReferencesBox to reveal itself
// (the list is collapsed by default) and scroll the reference into view. The
// box owns the expand state, so this is a window event rather than a direct
// DOM scroll — the target element may not exist until the box expands.
function revealReference(turnId: string, n: number) {
  window.dispatchEvent(
    new CustomEvent('references-reveal', { detail: { turnId, n } }),
  );
}

// TODO(demo-feedback): org narrative profiles sometimes render hyperlinks that
// "point to nothing" — the model emits a markdown link whose href is neither a
// resolvable entity:// target nor a real https URL, so it lands here as a dead
// link. Investigate whether the org narrative prompt is fabricating hrefs and
// either suppress bare links in that prompt or drop links that don't resolve to
// a known entity/citation before rendering.
function renderMarkdownLink(
  href: string | undefined,
  children: React.ReactNode,
  props: React.AnchorHTMLAttributes<HTMLAnchorElement>,
  onEntityClick?: (e: React.MouseEvent, entity: EntityRef) => void,
) {
  if (href?.startsWith('entity://') && onEntityClick) {
    const rest = href.slice('entity://'.length);
    const firstSeparator = rest.indexOf('/');
    const secondSeparator = rest.indexOf('/', firstSeparator + 1);
    const type = rest.slice(0, firstSeparator) as EntityType;
    const id = decodeURIComponent(rest.slice(firstSeparator + 1, secondSeparator));
    const label = decodeURIComponent(rest.slice(secondSeparator + 1));
    return (
      <Link
        className={`entity-mention${type === 'person' || type === 'organization' ? ` entity-mention--${type}` : ''}`}
        to={`/${type}/${id}`}
        onClick={(e) => onEntityClick(e, { id, type, label })}
      >
        {children}
      </Link>
    );
  }

  if (href?.startsWith('cite://')) {
    const rest = href.slice('cite://'.length);
    const sep = rest.lastIndexOf('/');
    const turnId = decodeURIComponent(rest.slice(0, sep));
    const n = rest.slice(sep + 1);
    const targetId = `${turnId}-ref-${n}`;
    return (
      <a
        href={`#${targetId}`}
        className="citation-link"
        title={`Reference [${n}]`}
        onClick={(e) => {
          // Let ctrl/cmd/shift/middle-click follow the native anchor so users
          // can open the fragment in a new tab — same UX as any hyperlink.
          if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return;
          e.preventDefault();
          revealReference(turnId, Number(n));
        }}
      >
        {children}
      </a>
    );
  }

  return (
    <a
      href={href?.startsWith('https://') ? href : undefined}
      target="_blank"
      rel="noopener noreferrer"
      {...props}
    >
      {children}
    </a>
  );
}

export const AiOutputBox: React.FC<AiOutputBoxProps> = ({
  summaryText = '',
  turnId,
  text,
  thinking = '',
  phase = 'full',
  isGenerating,
  promptType,
  promptLabel,
  topic,
  errored,
  mentionedEntities = [],
  backendSources = null,
  onEntityClick,
  onDelete,
  onStop,
}) => {
  const { t } = useTranslation();
  // Demo deployments show the raw chain-of-thought panel; regular installs only get
  // a "model is thinking…" status while reasoning streams.
  const demoMode = useDemoMode();

  // Liveness for the hidden-reasoning status: an elapsed-seconds tick plus the
  // growing size of the (invisible) reasoning trace prove the model is actually
  // working, not stuck — the animated dots alone run even when nothing streams.
  const [thinkingSeconds, setThinkingSeconds] = useState(0);
  useEffect(() => {
    if (!isGenerating) {
      setThinkingSeconds(0);
      return;
    }
    const startedAt = Date.now();
    const timer = window.setInterval(
      () => setThinkingSeconds(Math.floor((Date.now() - startedAt) / 1000)),
      1000,
    );
    return () => window.clearInterval(timer);
  }, [isGenerating]);
  const thinkingWords = thinking ? thinking.trim().split(/\s+/).length : 0;
  const deleteLabel = t('outputbox.deleteResponse');
  const stopLabel = t('buttons.stopButton');

  // Single-line title: either the prompt name only, or prompt plus the topic the user ran with.
  const baseLabel = promptLabel ?? t('outputbox.header');
  const headerTitle =
    topic && topic.trim().length > 0
      ? t('outputbox.titleWithFocus', { label: baseLabel, topic: topic.trim() })
      : baseLabel;

  // Strip the trailing **Sources** block (when present) and always
  // linkify inline `[N]` / `(Source: [N])` markers — both during and
  // after streaming so the user sees clickable superscript citations as
  // they appear, not only once the answer concludes. Entity highlighting
  // still waits until generation ends because mentioned-entities list
  // stabilises post-stream.
  const { processedText, sources, citedNumbers } = useMemo(() => {
    if (!text) {
      return { processedText: text, sources: [] as SourceRef[], citedNumbers: [] as number[] };
    }
    const parsed = extractSources(text);
    // Source resolution order:
    //   1. Backend-provided list (always reliable when present).
    //   2. The LLM's trailing **Sources** block (parsed from the answer).
    //   3. Nothing — references box stays hidden rather than showing
    //      placeholder rows.
    // The merge step adds a placeholder only for citation numbers that are
    // referenced inline but missing from the chosen source list, so the
    // anchor target always exists.
    const sourcesFromBackend: SourceRef[] = (backendSources ?? [])
      .filter((s) => s.title)
      .map((s) => {
        const rawTitle = (s.title as string).trim();
        const title = sanitizeSourceTitleForDisplay(rawTitle) || rawTitle;
        return {
          n: s.n,
          title,
          url: isRealDoi(s.doi) ? `https://doi.org/${s.doi}` : undefined,
          doi: isRealDoi(s.doi) ? s.doi ?? undefined : undefined,
        };
      })
      .filter((s) => s.title);
    const baseSources = sourcesFromBackend.length > 0 ? sourcesFromBackend : parsed.sources;
    // Build the authoritative set of valid citation numbers. The backend
    // emits the `sources` SSE frame BEFORE any tokens, so by the time the
    // user sees prose this set already covers every retrieved document.
    // We also include numbers from the LLM's trailing **Sources** block as
    // a defensive fallback, in case `backendSources` is unavailable.
    // Passing this set into linkifyCitations prevents stray `[2020]`-style
    // year tags (which the LLM sometimes emits where the prompt asked for
    // `*(2020)*`) from being rendered as broken citation links and showing
    // up in the references box as "Document [2020] (title not provided)".
    const validNumbers = new Set<number>();
    for (const s of sourcesFromBackend) validNumbers.add(s.n);
    for (const s of parsed.sources) validNumbers.add(s.n);
    const linkified = linkifyCitations(parsed.prose, turnId, validNumbers);
    // The references box should list only documents the answer actually cites,
    // not the full retrieved set. However, we now support a "Show all" toggle
    // in the ReferencesBox, so we pass all sources but keep track of which
    // were cited.
    const merged = baseSources.length > 0 || linkified.citedNumbers.length > 0
      ? mergeSources(
          baseSources,
          linkified.citedNumbers,
          (n) => t('outputbox.unknownSourceTitle', { n, defaultValue: 'Document [{{n}}]' }),
          validNumbers,
        )
      : [];
    const highlighted = isGenerating
      ? linkified.text
      : highlightEntitiesInText(linkified.text, mentionedEntities);
    return { processedText: highlighted, sources: merged, citedNumbers: linkified.citedNumbers };
  }, [text, isGenerating, mentionedEntities, turnId, t, backendSources]);

  // Narrative profile and CV: show the full retrieval set in the references box.
  const isNarrativeSynthesis =
    promptType === 'laymansummary' || promptType === 'cv';
  const showReferencesBox =
    sources.length > 0 && (isNarrativeSynthesis || citedNumbers.length > 0);

  const processedSummaryText = useMemo(() => {
    if (!summaryText) return summaryText;
    const clean = sanitizeModelHtml(summaryText);
    if (isGenerating) return clean;
    return highlightEntitiesInText(clean, mentionedEntities);
  }, [summaryText, isGenerating, mentionedEntities]);

  const isEmpty = !summaryText && !text && !isGenerating;
  const showSummaryBox = Boolean(summaryText) || phase === 'summary';

  // Wider spacing for Markdown lists in recent-publications runs (title + year/type/summary lines).
  const isRecentPublicationsLayout =
    promptType === 'recentpublications' || promptType === 'recentpublicationsbytopic';

  const outputBoxClassNames = [
    'ai-output-box',
    errored ? 'errored' : '',
    isRecentPublicationsLayout ? 'ai-output-box--recent-publications' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className="ai-output-box-container">
      <div className="ai-output-box-header">
        <h3>{headerTitle}</h3>
        {isGenerating && onStop ? (
          <button
            type="button"
            className="btn btn--sm btn--stop"
            onClick={onStop}
            aria-label={stopLabel}
            title={stopLabel}
          >
            {stopLabel}
          </button>
        ) : !isGenerating && onDelete ? (
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => onDelete(turnId)}
            aria-label={deleteLabel}
            title={deleteLabel}
          >
            {deleteLabel}
          </button>
        ) : null}
      </div>

      <div className={outputBoxClassNames}>
        {isEmpty ? (
          <span style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>
            {t('outputbox.outputPlaceholder')}
          </span>
        ) : (
          <>
            {isGenerating && !text && !summaryText && (
              <div className="generating-indicator" aria-live="polite">
                <span className="generating-dots">
                  <span />
                  <span />
                  <span />
                </span>
                {/* Outside demo mode the chain-of-thought stays internal — while
                    reasoning streams (before answer tokens), say so instead of the
                    generic "generating". */}
                {thinking && !demoMode
                  ? t('outputbox.modelThinkingLive', {
                      seconds: thinkingSeconds,
                      words: thinkingWords,
                    })
                  : t('outputbox.generating')}
              </div>
            )}
            {thinking && demoMode ? (
              <details className="thinking-panel" open={isGenerating || undefined}>
                <summary className="thinking-panel__summary">
                  {t('outputbox.reasoningTitle')}
                </summary>
                <div className="thinking-panel__body">{thinking}</div>
              </details>
            ) : null}
            {showSummaryBox ? (
              <div className={`summary-box${phase === 'summary' && isGenerating && !summaryText ? ' summary-loading' : ''}`}>
                {summaryText ? (
                  <ReactMarkdown
                    urlTransform={(url) => (url.startsWith('https://') || url.startsWith('entity://') || url.startsWith('cite://') ? url : '')}
                    components={{
                      a: ({ href, children, ...props }) =>
                        renderMarkdownLink(href, children, props, onEntityClick),
                    }}
                  >
                    {processedSummaryText}
                  </ReactMarkdown>
                ) : (
                  <span className="summary-placeholder">{t('outputbox.summaryLoading')}</span>
                )}
              </div>
            ) : null}

            {text ? (
              <div className={`full-answer${isGenerating && !summaryText && text ? ' generating' : ''}`}>
                <ReactMarkdown
                  urlTransform={(url) => (url.startsWith('https://') || url.startsWith('entity://') || url.startsWith('cite://') ? url : '')}
                  components={{
                    a: ({ href, children, ...props }) =>
                      renderMarkdownLink(href, children, props, onEntityClick),
                  }}
                >
                  {processedText}
                </ReactMarkdown>
                {showReferencesBox && (
                  <ReferencesBox
                    sources={sources}
                    citedNumbers={citedNumbers}
                    turnId={turnId}
                  />
                )}
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
};
