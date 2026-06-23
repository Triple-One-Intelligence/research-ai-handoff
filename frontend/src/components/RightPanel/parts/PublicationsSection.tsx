// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type {
  ChangeEvent,
  KeyboardEvent,
  MouseEvent,
  RefObject,
} from "react";
import { useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";
import { PAGE_SIZE } from "../constants";
import type {
  Publication,
  PublicationsSort,
  SectionCount,
  SectionState,
} from "../../../types/types";
import { IconPublication } from "../../../assets/icons";
import CollapsibleCard from "../CollapsibleCard";
import PublicationItem from "./PublicationItem";
import { SelectControl } from "../../common/SelectControl";
import SectionOptionsPanel from "./SectionOptionsPanel";
import { ConnectionListLoadMoreSkeleton } from "./ConnectionListSkeleton";

interface PublicationsSectionProps {
  entityKey: string;
  publications: Publication[];
  pagination: SectionState;
  totalCountAuthoritative?: SectionCount | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  publicationsSort: PublicationsSort;
  onPublicationsSortChange: (sort: PublicationsSort) => void;
  titleFilter: string;
  onTitleFilterChange: (value: string) => void;
  filterPending?: boolean;
  categoryFilter: string;
  onCategoryFilterChange: (value: string) => void;
  pubYearFromRaw: string;
  pubYearToRaw: string;
  parsedYearFrom: number | undefined;
  parsedYearTo: number | undefined;
  maxPublicationYear: number;
  onPubYearFromChange: (e: ChangeEvent<HTMLInputElement>) => void;
  onPubYearToChange: (e: ChangeEvent<HTMLInputElement>) => void;
  onPubYearKeyDown: (
    field: "from" | "to",
  ) => (e: KeyboardEvent<HTMLInputElement>) => void;
  onPubYearSpinnerMouseDown: (
    field: "from" | "to",
  ) => (e: MouseEvent<HTMLInputElement>) => void;
  onLoadMore: () => Promise<void>;
  loadMoreRowRef: RefObject<HTMLDivElement | null>;
}

function PublicationsSection({
  entityKey,
  publications,
  pagination,
  totalCountAuthoritative,
  open,
  onOpenChange,
  publicationsSort,
  onPublicationsSortChange,
  titleFilter,
  onTitleFilterChange,
  filterPending,
  categoryFilter,
  onCategoryFilterChange,
  pubYearFromRaw,
  pubYearToRaw,
  parsedYearFrom,
  parsedYearTo,
  maxPublicationYear,
  onPubYearFromChange,
  onPubYearToChange,
  onPubYearKeyDown,
  onPubYearSpinnerMouseDown,
  onLoadMore,
  loadMoreRowRef,
}: PublicationsSectionProps) {
  const { t } = useTranslation();
  const publicationFilterOptionsSummary = t(
    "rightPanel.publicationFilterOptions",
  );

  const categoriesFromPublications = useMemo(() => {
    const seen = new Set<string>();
    for (const pub of publications) {
      if (pub.category) seen.add(pub.category);
    }
    return Array.from(seen).sort();
  }, [publications]);

  // Keep the last known category list while publications are cleared for a
  // refetch skeleton — otherwise the category filter vanishes during loading.
  const stableCategoriesRef = useRef<string[]>([]);
  const lastEntityKeyRef = useRef(entityKey);
  if (lastEntityKeyRef.current !== entityKey) {
    lastEntityKeyRef.current = entityKey;
    stableCategoriesRef.current = [];
  }
  if (categoriesFromPublications.length > 0) {
    stableCategoriesRef.current = categoriesFromPublications;
  }

  const categoryOptions = useMemo(() => {
    const stable = stableCategoriesRef.current;
    if (!categoryFilter || stable.includes(categoryFilter)) {
      return stable;
    }
    return [...stable, categoryFilter].sort();
  }, [categoriesFromPublications, categoryFilter]);

  // Category filter remains client-side (no backend support needed — categories
  // are few and already loaded with the current page).
  const filteredPublications = categoryFilter
    ? publications.filter((p) => p.category === categoryFilter)
    : publications;

  const publicationsLeading = (
    <div className="right-panel-section-toolbar">
      <div
        className="right-panel-section-field"
        role="group"
        aria-label={t("rightPanel.sortPublications")}
      >
        <span>{t("rightPanel.sortPublications")}</span>
        <SelectControl
          detached
          value={publicationsSort}
          onChange={(e) =>
            onPublicationsSortChange(e.target.value as PublicationsSort)
          }
        >
          {/* TODO(demo-feedback): add a "most cited" / impact sort once a citation
              count is harvested onto ResearchOutput. Co-authorship-based sorts
              don't apply to a single publication, so year/title is the full set
              for now. */}
          <option value="year_desc">{t("rightPanel.sortYearDesc")}</option>
          <option value="year_asc">{t("rightPanel.sortYearAsc")}</option>
          <option value="title_asc">{t("rightPanel.sortTitleAsc")}</option>
          <option value="title_desc">{t("rightPanel.sortTitleDesc")}</option>
        </SelectControl>
      </div>
      <label className="right-panel-section-field">
        <input
          type="search"
          className="right-panel-toolbar-input right-panel-toolbar-input--grow"
          placeholder={t("rightPanel.searchByTitle")}
          value={titleFilter}
          onChange={(e) => onTitleFilterChange(e.target.value)}
          aria-label={t("rightPanel.searchByTitle")}
        />
      </label>
      <SectionOptionsPanel summary={publicationFilterOptionsSummary}>
        {categoryOptions.length > 0 && (
          <div
            className="right-panel-section-field"
            role="group"
            aria-label={t("rightPanel.categoryLabel")}
          >
            <span>{t("rightPanel.categoryLabel")}</span>
            <SelectControl
              detached
              value={categoryFilter}
              onChange={(e) => onCategoryFilterChange(e.target.value)}
            >
              <option value="">{t("rightPanel.categoryAll")}</option>
              {categoryOptions.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </SelectControl>
          </div>
        )}
        <div className="right-panel-section-field right-panel-year-range-field">
          <span>{t("rightPanel.yearLabel")}</span>
          <div
            className="right-panel-year-range-row"
            role="group"
            aria-label={`${t("rightPanel.yearFrom")} – ${t("rightPanel.yearTo")}`}
          >
            <label className="right-panel-year-range-inline">
              <span>{t("rightPanel.yearFromInline")}</span>
              <input
                type="number"
                className="right-panel-toolbar-input"
                inputMode="numeric"
                placeholder="-"
                min={0}
                max={parsedYearTo ?? maxPublicationYear}
                value={pubYearFromRaw}
                onChange={onPubYearFromChange}
                onKeyDown={onPubYearKeyDown("from")}
                onMouseDown={onPubYearSpinnerMouseDown("from")}
                aria-label={t("rightPanel.yearFrom")}
              />
            </label>
            <label className="right-panel-year-range-inline">
              <span>{t("rightPanel.yearToInline")}</span>
              <input
                type="number"
                className="right-panel-toolbar-input"
                inputMode="numeric"
                placeholder="-"
                min={parsedYearFrom ?? 0}
                max={maxPublicationYear}
                value={pubYearToRaw}
                onChange={onPubYearToChange}
                onKeyDown={onPubYearKeyDown("to")}
                onMouseDown={onPubYearSpinnerMouseDown("to")}
                aria-label={t("rightPanel.yearTo")}
              />
            </label>
          </div>
        </div>
      </SectionOptionsPanel>
    </div>
  );

  return (
    <CollapsibleCard
      title={t("rightPanel.publications")}
      icon={<IconPublication className="collapsible-card-icon-svg" />}
      totalCount={publications.length}
      filteredCount={filteredPublications.length}
      hasMore={pagination.hasMore}
      totalCountAuthoritative={totalCountAuthoritative}
      loading={pagination.loading}
      filterPending={filterPending}
      open={open}
      onOpenChange={onOpenChange}
      emptyMessage={t("rightPanel.emptyPublications")}
      noMatchMessage={t("rightPanel.noFilterMatches")}
      hasActiveFilter={!!titleFilter || !!categoryFilter}
      skeletonVariant="publication"
      leadingContent={publicationsLeading}
    >
      <ul className="connection-list">
        {filteredPublications.map((pub) => (
          <PublicationItem key={pub.doi} pub={pub} />
        ))}
      </ul>
      <ConnectionListLoadMoreSkeleton
        variant="publication"
        loading={pagination.loading}
        hasLoadedItems={publications.length > 0}
      />
      {pagination.hasMore && filteredPublications.length >= PAGE_SIZE && (
        <div className="load-more-row" ref={loadMoreRowRef}>
          <button
            type="button"
            className="btn btn--md btn--block"
            onClick={onLoadMore}
            disabled={pagination.loading}
          >
            {pagination.loading
              ? t("rightPanel.loadingMore")
              : t("rightPanel.loadMore")}
          </button>
        </div>
      )}
    </CollapsibleCard>
  );
}

export default PublicationsSection;
