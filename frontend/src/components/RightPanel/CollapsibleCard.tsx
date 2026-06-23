// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode, MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { IconChevronRight } from '../../assets/icons';
import { useCountUp } from '../../hooks/useCountUp';
import {
  ConnectionListSkeleton,
  type ConnectionListSkeletonVariant,
} from './parts/ConnectionListSkeleton';


/**
 * Props for CollapsibleCard, describing section label, loaded count, and empty/filter messages.
 */
export interface CollapsibleCardProps {
  title: string;
  /** Icon rendered in a colored square at the left of the header. */
  icon?: ReactNode;
  /** Loaded dataset size (before local in-memory filters). */
  totalCount: number;
  /** Size after local filter/sort; used for empty/no-match states. */
  filteredCount: number;
  /** Cursor pagination state. When true, badge is rendered as loaded lower-bound (e.g. 10+). */
  hasMore: boolean;
  /**
   * Authoritative section size from `/connections/counts` when available. Drives the
   * badge in preference to `totalCount`+`hasMore` so users see the real number
   * (e.g. "47") rather than a paginated lower-bound ("10+"). `capped: true` means
   * the cypher hit its server-side cap and the badge renders as `{count}+`.
   * Null while the count fetch is in flight — falls back to the loaded-lower-bound display.
   */
  totalCountAuthoritative?: { count: number; capped: boolean } | null;
  /**
   * When true, the card renders an in-progress placeholder instead of the empty state
   * while the initial section fetch is in flight. Lets the right panel's progressive
   * loader paint the outer chrome immediately and fill each section independently as
   * its fetch resolves, rather than blocking the entire panel on the slowest section.
   */
  loading?: boolean;
  /**
   * When true, the user has typed a new filter that has not yet been sent to the API
   * (debounce is pending). Replaces any stale results with a loading skeleton so the
   * old filtered list is not shown alongside the new (different) search input.
   */
  filterPending?: boolean;
  /** Layout variant for the in-section loading skeleton (matches list entry type). */
  skeletonVariant?: ConnectionListSkeletonVariant;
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
  /**
   * When true, treats an empty result set as "no matches for the active filter"
   * rather than "section has no data" — shows `leadingContent + noMatchMessage`
   * instead of `emptyMessage`. Set when a search/filter is active.
   */
  hasActiveFilter?: boolean;
  children: ReactNode;
}

/**
 * CollapsibleCard renders a reusable <details> section with header, count badge, and body content.
 * It shows empty states when no items are loaded or when local filtering hides all loaded items.
 */
const CollapsibleCard = ({
  title,
  icon,
  totalCount,
  filteredCount,
  hasMore,
  totalCountAuthoritative,
  loading = false,
  filterPending = false,
  skeletonVariant = 'person',
  open,
  onOpenChange,
  emptyMessage,
  noMatchMessage,
  leadingContent,
  hasActiveFilter = false,
  children,
}: CollapsibleCardProps) => {
  const { t } = useTranslation();
  const showFilterEmpty = (totalCount > 0 && filteredCount === 0) || (totalCount === 0 && hasActiveFilter);
  const showSectionSkeleton = filterPending || (totalCount === 0 && loading);

  // Badge picks the most informative source available, in this order:
  //  1. `totalCountAuthoritative` from `/connections/counts` — exact number ("47")
  //     or capped ("500+") when the server hit its cap (publications are uncapped,
  //     so they always resolve to the true total).
  //  2. Loaded lower-bound: paginated `{loaded}+` if more pages exist, else exact.
  // The displayed number animates up to its target (useCountUp) so it visibly ticks
  // up to the real total as the section loads, rather than snapping or showing "500+".
  const targetCount = totalCountAuthoritative ? totalCountAuthoritative.count : totalCount;
  const showPlus = totalCountAuthoritative ? totalCountAuthoritative.capped : hasMore;
  const animatedCount = useCountUp(targetCount);
  const paginatedBadgeText = showPlus
    ? `${animatedCount.toLocaleString()}+`
    : animatedCount.toLocaleString();
  const paginatedBadgeTitle = showPlus
    ? t('rightPanel.loadedCountWithMore', { count: targetCount })
    : t('rightPanel.loadedCountExact', { count: targetCount });

  const handleSummaryClick = (e: MouseEvent<HTMLElement>) => {
    // Prevent the native <details> toggle — open state is controlled by React only.
    e.preventDefault();
    onOpenChange(!open);
  };

  return (
    <details className="collapsible-card" open={open}>
      <summary
        className="btn btn--md btn--disclosure collapsible-card-header"
        onClick={handleSummaryClick}
      >
        {icon && (
          <span className="collapsible-card-icon" aria-hidden>
            {icon}
          </span>
        )}
        <span className="collapsible-card-title">{title}</span>
        <span className="collapsible-card-count" title={paginatedBadgeTitle} aria-label={paginatedBadgeTitle}>
          {paginatedBadgeText}
        </span>
        <IconChevronRight className="btn__chevron collapsible-card-chevron" />
      </summary>
      <div className="collapsible-card-body">
        {showSectionSkeleton ? (
          <>
            {/* The debounce for the new filter is still pending — hide stale results
                and show a skeleton with the search controls visible so the input stays focused. */}
            {leadingContent}
            <ConnectionListSkeleton variant={skeletonVariant} />
          </>
        ) : totalCount === 0 && !hasActiveFilter ? (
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
