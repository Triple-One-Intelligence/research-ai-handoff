// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { PAGE_SIZE } from "../constants";
import type {
  EntitySuggestion,
  NameSort,
  SectionCount,
  SectionState,
} from "../../../types/types";
import { IconPerson, IconPeople } from "../../../assets/icons";
import ExpandableTruncatedText from "../../common/ExpandableTruncatedText";
import { SelectControl } from "../../common/SelectControl";
import CollapsibleCard from "../CollapsibleCard";
import { ConnectionListLoadMoreSkeleton } from "./ConnectionListSkeleton";

interface PeopleSectionProps {
  isOrganization: boolean;
  items: Array<{ author_id: string; name: string }>;
  pagination: SectionState;
  totalCountAuthoritative?: SectionCount | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  peopleNameSort: NameSort;
  onPeopleNameSortChange: (sort: NameSort) => void;
  nameFilter: string;
  onNameFilterChange: (value: string) => void;
  filterPending?: boolean;
  onLoadMore: () => Promise<void>;
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
  loadMoreRowRef: RefObject<HTMLDivElement | null>;
}

function PeopleSection({
  isOrganization,
  items,
  pagination,
  totalCountAuthoritative,
  open,
  onOpenChange,
  peopleNameSort,
  onPeopleNameSortChange,
  nameFilter,
  onNameFilterChange,
  filterPending,
  onLoadMore,
  onSelectEntity,
  loadMoreRowRef,
}: PeopleSectionProps) {
  const { t } = useTranslation();
  const peopleListTitle = isOrganization
    ? t("rightPanel.members")
    : t("rightPanel.collaborators");
  const peopleEmptyMessage = isOrganization
    ? t("rightPanel.emptyMembers")
    : t("rightPanel.emptyCollaborators");
  const peopleSortLabel = isOrganization
    ? t("rightPanel.sortMembers")
    : t("rightPanel.sortCollaborators");

  const peopleLeading = (
    <div className="right-panel-section-toolbar">
      <div className="right-panel-section-field" role="group" aria-label={peopleSortLabel}>
        <span>{peopleSortLabel}</span>
        <SelectControl
          detached
          value={peopleNameSort}
          onChange={(e) => onPeopleNameSortChange(e.target.value as NameSort)}
        >
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
          <option value="name_desc">{t("rightPanel.nameDesc")}</option>
          <option value="outputs_desc">{t("rightPanel.outputsDesc")}</option>
        </SelectControl>
      </div>
      <label className="right-panel-section-field">
        <input
          type="search"
          className="right-panel-toolbar-input right-panel-toolbar-input--grow"
          placeholder={t("rightPanel.searchByName")}
          value={nameFilter}
          onChange={(e) => onNameFilterChange(e.target.value)}
          aria-label={t("rightPanel.searchByName")}
        />
      </label>
    </div>
  );

  return (
    <CollapsibleCard
      title={peopleListTitle}
      icon={<IconPeople className="collapsible-card-icon-svg" />}
      totalCount={items.length}
      filteredCount={items.length}
      hasMore={pagination.hasMore}
      totalCountAuthoritative={totalCountAuthoritative}
      loading={pagination.loading}
      filterPending={filterPending}
      open={open}
      onOpenChange={onOpenChange}
      emptyMessage={peopleEmptyMessage}
      noMatchMessage={t("rightPanel.noFilterMatches")}
      hasActiveFilter={!!nameFilter}
      skeletonVariant="person"
      leadingContent={peopleLeading}
    >
      <ul className="connection-list">
        {items.map((p) => (
          <li key={p.author_id}>
            <Link
              className="connection-item person clickable"
              to={`/person/${p.author_id}`}
              onClick={(e) =>
                onSelectEntity(e, {
                  id: p.author_id,
                  type: "person",
                  label: p.name,
                })
              }
            >
              <span className="entity-type-badge person" aria-hidden>
                <IconPerson />
              </span>
              <ExpandableTruncatedText
                text={p.name}
                lines={2}
                expandLabel={t("rightPanel.showFullName")}
                collapseLabel={t("rightPanel.hideFullName")}
              />
            </Link>
          </li>
        ))}
      </ul>
      <ConnectionListLoadMoreSkeleton
        variant="person"
        loading={pagination.loading}
        hasLoadedItems={items.length > 0}
      />
      {pagination.hasMore && items.length >= PAGE_SIZE && (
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

export default PeopleSection;
