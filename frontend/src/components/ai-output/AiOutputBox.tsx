// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import './AiOutputBox.css';
import { useTranslation } from 'react-i18next';
import type { EntityRef, EntityType } from '../../types/types';

interface AiOutputBoxProps {
  summaryText?: string;
  text: string;
  phase?: 'full' | 'summary';
  isGenerating: boolean;
  promptLabel?: string;
  errored?: boolean;
  mentionedEntities?: EntityRef[];
  onEntityClick?: (entity: EntityRef) => void;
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
    result += `[${original.replace(/[\[\]()]/g, '\\$&')}](entity://${entity.type}/${encodedId}/${encodedLabel})`;
    cursor = end;
  }
  result += text.slice(cursor);
  return result;
}

function renderMarkdownLink(
  href: string | undefined,
  children: React.ReactNode,
  props: React.AnchorHTMLAttributes<HTMLAnchorElement>,
  onEntityClick?: (entity: EntityRef) => void,
) {
  if (href?.startsWith('entity://') && onEntityClick) {
    const rest = href.slice('entity://'.length);
    const firstSeparator = rest.indexOf('/');
    const secondSeparator = rest.indexOf('/', firstSeparator + 1);
    const type = rest.slice(0, firstSeparator) as EntityType;
    const id = decodeURIComponent(rest.slice(firstSeparator + 1, secondSeparator));
    const label = decodeURIComponent(rest.slice(secondSeparator + 1));
    return (
      <mark
        className={`entity-mention${type === 'person' || type === 'organization' ? ` entity-mention--${type}` : ''}`}
        role="button"
        tabIndex={0}
        onClick={() => onEntityClick({ id, type, label })}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            onEntityClick({ id, type, label });
          }
        }}
      >
        {children}
      </mark>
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
  text,
  phase = 'full',
  isGenerating,
  promptLabel,
  errored,
  mentionedEntities = [],
  onEntityClick,
}) => {
  const { t } = useTranslation();

  // Only process after generation is done to avoid mid-stream flickering.
  const processedText = useMemo(() => {
    if (isGenerating || !text) return text;
    return highlightEntitiesInText(text, mentionedEntities);
  }, [text, isGenerating, mentionedEntities]);

  const processedSummaryText = useMemo(() => {
    if (isGenerating || !summaryText) return summaryText;
    return highlightEntitiesInText(summaryText, mentionedEntities);
  }, [summaryText, isGenerating, mentionedEntities]);

  const isEmpty = !summaryText && !text && !isGenerating;
  const showSummaryBox = Boolean(summaryText) || phase === 'summary';

  return (
    <div className="ai-output-box-container">
      <div className="ai-output-box-header">
        <h3>{promptLabel ?? t('middlePanel.header')}</h3>
      </div>

      <div className={`ai-output-box ${errored ? 'errored' : ''}`}>
        {isEmpty ? (
          <span style={{ color: '#888', fontStyle: 'italic' }}>
            {t('middlePanel.outputPlaceholder')}
          </span>
        ) : (
          <>
            {showSummaryBox ? (
              <div className={`summary-box${phase === 'summary' && isGenerating && !summaryText ? ' summary-loading' : ''}`}>
                {summaryText ? (
                  <ReactMarkdown
                    urlTransform={(url) => (url.startsWith('https://') || url.startsWith('entity://') ? url : '')}
                    components={{
                      a: ({ href, children, ...props }) =>
                        renderMarkdownLink(href, children, props, onEntityClick),
                    }}
                  >
                    {processedSummaryText}
                  </ReactMarkdown>
                ) : (
                  <span className="summary-placeholder">{t('middlePanel.summaryLoading')}</span>
                )}
              </div>
            ) : null}

            {text ? (
              <div className={`full-answer${isGenerating && !summaryText ? ' generating' : ''}`}>
                <ReactMarkdown
                  urlTransform={(url) => (url.startsWith('https://') || url.startsWith('entity://') ? url : '')}
                  components={{
                    a: ({ href, children, ...props }) =>
                      renderMarkdownLink(href, children, props, onEntityClick),
                  }}
                >
                  {processedText}
                </ReactMarkdown>
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
};
