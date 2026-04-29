// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

/**
 * Props for CollapsibleCard, describing section label, loaded count, and empty/filter messages.
 */
export interface CollapsibleCardProps {
  title: string;
  /** Loaded dataset size (before local in-memory filters). */
  totalCount: number;
  /** Size after local filter/sort; used for empty/no-match states. */
  filteredCount: number;
  /** Cursor pagination state. When true, badge is rendered as loaded lower-bound (e.g. 10+). */
  hasMore: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Shown when `totalCount === 0`. */
  emptyMessage: string;
  /** Shown when filter hides all items but section has data. */
  noMatchMessage: string;
  /**
   * Optional block always shown at the top of the body when `totalCount > 0`
   * (e.g. per-section sort controls), including when the filtered list is empty
   * so users can change options without losing access.
   */
  leadingContent?: ReactNode;
  children: ReactNode;
}

/**
 * CollapsibleCard renders a reusable <details> section with header, count badge, and body content.
 * It shows empty states when no items are loaded or when local filtering hides all loaded items.
 */
const CollapsibleCard = ({
  title,
  totalCount,
  filteredCount,
  hasMore,
  open,
  onOpenChange,
  emptyMessage,
  noMatchMessage,
  leadingContent,
  children,
}: CollapsibleCardProps) => {
  const { t } = useTranslation();
  const showFilterEmpty = totalCount > 0 && filteredCount === 0;
  const paginatedBadgeText = hasMore ? `${totalCount}+` : String(totalCount);
  const paginatedBadgeTitle = hasMore
    ? t('rightPanel.loadedCountWithMore', { count: totalCount })
    : t('rightPanel.loadedCountExact', { count: totalCount });

  return (
    <details
      className="collapsible-card"
      open={open}
      onToggle={(e) => onOpenChange(e.currentTarget.open)}
    >
      <summary className="collapsible-card-header">
        <span className="collapsible-card-title">{title}</span>
        <span className="collapsible-card-count-wrap">
          <span className="collapsible-card-count" title={paginatedBadgeTitle} aria-label={paginatedBadgeTitle}>
            {paginatedBadgeText}
          </span>
        </span>
      </summary>
      <div className="collapsible-card-body">
        {totalCount === 0 ? (
          <p className="collapsible-card-empty">{emptyMessage}</p>
        ) : (
          <>
            {leadingContent}
            {showFilterEmpty ? (
              <p className="collapsible-card-empty collapsible-card-empty--filter">{noMatchMessage}</p>
            ) : (
              children
            )}
          </>
        )}
      </div>
    </details>
  );
};

export default CollapsibleCard;
