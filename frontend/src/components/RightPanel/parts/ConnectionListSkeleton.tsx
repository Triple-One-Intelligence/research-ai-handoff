// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from 'react-i18next';
import { PAGE_SIZE } from '../constants';

export type ConnectionListSkeletonVariant = 'person' | 'organization' | 'publication';

const NAME_WIDTHS = ['72%', '58%', '80%'] as const;
const PUB_TITLE_WIDTHS = ['88%', '70%', '92%'] as const;
const PUB_META_WIDTHS = ['38%', '28%', '42%'] as const;
interface ConnectionListSkeletonProps {
  variant: ConnectionListSkeletonVariant;
  rows?: number;
}

/** Mirrors ExpandableTruncatedText (no toggle while loading). */
function TruncatedTextSkeleton({
  className,
  width,
}: {
  className?: string;
  width?: string;
}) {
  const textClassName = className
    ? `${className} expandable-truncated-text__collapsed-2 connection-skeleton-fill`
    : 'expandable-truncated-text__collapsed-2 connection-skeleton-fill';

  return (
    <div className="expandable-truncated-text">
      <div className="expandable-truncated-text__content-wrap">
        <span
          className={textClassName}
          style={width ? { width } : undefined}
          aria-hidden
        >
          &#8203;
        </span>
      </div>
    </div>
  );
}

function PersonOrganizationSkeletonItem({
  variant,
  index,
}: {
  variant: 'person' | 'organization';
  index: number;
}) {
  return (
    <div
      className={`connection-item ${variant} connection-item--skeleton`}
      aria-hidden
    >
      <span
        className={`entity-type-badge ${variant} connection-skeleton-fill`}
        aria-hidden
      />
      <TruncatedTextSkeleton width={NAME_WIDTHS[index % NAME_WIDTHS.length]} />
    </div>
  );
}

function PublicationSkeletonItem({ index }: { index: number }) {
  return (
    <li
      className="connection-item publication connection-item--skeleton"
      aria-hidden
    >
      <span
        className="entity-type-badge publication connection-skeleton-fill"
        aria-hidden
      />
      <div className="publication-info">
        <TruncatedTextSkeleton
          className="publication-title"
          width={PUB_TITLE_WIDTHS[index % PUB_TITLE_WIDTHS.length]}
        />
        <span
          className="publication-meta connection-skeleton-fill"
          style={{ width: PUB_META_WIDTHS[index % PUB_META_WIDTHS.length] }}
          aria-hidden
        >
          &#8203;
        </span>
        <div role="presentation">
          <div className="doi-row">
            <span className="version-doi connection-skeleton-fill" aria-hidden>
              &#8203;
            </span>
            <div className="doi-actions">
              <span className="btn btn--icon connection-skeleton-fill" aria-hidden />
              <span className="btn btn--icon connection-skeleton-fill" aria-hidden />
            </div>
          </div>
        </div>
      </div>
    </li>
  );
}

/**
 * Loading placeholder using the same DOM structure and classes as real connection
 * entries so layout, typography, and spacing match exactly.
 */
export function ConnectionListSkeleton({
  variant,
  rows,
}: ConnectionListSkeletonProps) {
  const { t } = useTranslation();
  const rowCount = rows ?? PAGE_SIZE;

  return (
    <ul
      className="connection-list connection-list--skeleton"
      aria-busy="true"
      aria-label={t('rightPanel.loadingConnections')}
    >
      {Array.from({ length: rowCount }, (_, i) =>
        variant === 'publication' ? (
          <PublicationSkeletonItem key={i} index={i} />
        ) : (
          <li key={i}>
            <PersonOrganizationSkeletonItem variant={variant} index={i} />
          </li>
        ),
      )}
    </ul>
  );
}

/** Skeleton rows appended below an existing page while the next cursor page loads. */
export function ConnectionListLoadMoreSkeleton({
  variant,
  loading,
  hasLoadedItems,
}: {
  variant: ConnectionListSkeletonVariant;
  loading: boolean;
  hasLoadedItems: boolean;
}) {
  if (!loading || !hasLoadedItems) return null;
  return <ConnectionListSkeleton variant={variant} />;
}
