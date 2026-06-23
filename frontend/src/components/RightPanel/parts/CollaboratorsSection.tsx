// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { PAGE_SIZE } from "../constants";
import type {
  EntitySuggestion,
  NameSort,
  PersonRef,
  SectionCount,
  SectionState,
} from "../../../types/types";
import { IconPeople, IconPerson } from "../../../assets/icons";
import ExpandableTruncatedText from "../../common/ExpandableTruncatedText";
import { SelectControl } from "../../common/SelectControl";
import CollapsibleCard from "../CollapsibleCard";

interface CollaboratorsSectionProps {
  items: PersonRef[];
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
  /** Per-group pagination: each half (internal/external) pages independently. */
  internalHasMore?: boolean;
  externalHasMore?: boolean;
  onLoadMoreGroup?: (group: "internal" | "external") => Promise<void>;
  /** Hide the external group entirely (e.g. on external researchers, where only
   *  UU connections are reliable). */
  internalOnly?: boolean;
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
  loadMoreRowRef: RefObject<HTMLDivElement | null>;
}

function PersonItem({
  person,
  onSelectEntity,
}: {
  person: PersonRef;
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
}) {
  const { t } = useTranslation();
  const isExternal = person.is_internal === false;

  // External people are clickable too — the new database carries their outputs
  // and co-author network — they are only excluded from the search bar. The
  // muted styling keeps the internal/external distinction visible.
  return (
    <Link
      className={isExternal ? "connection-item person clickable external" : "connection-item person clickable"}
      title={isExternal ? t("rightPanel.externalPersonTooltip") : undefined}
      to={`/person/${person.author_id}`}
      onClick={(e) =>
        onSelectEntity(e, {
          id: person.author_id,
          type: "person",
          label: person.name,
        })
      }
    >
      <span className="entity-type-badge person" aria-hidden>
        <IconPerson />
      </span>
      <ExpandableTruncatedText
        text={person.name}
        lines={2}
        expandLabel={t("rightPanel.showFullName")}
        collapseLabel={t("rightPanel.hideFullName")}
      />
    </Link>
  );
}

function CollaboratorsSection({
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
  internalHasMore: internalServerHasMore,
  externalHasMore: externalServerHasMore,
  onLoadMoreGroup,
  internalOnly = false,
  onSelectEntity,
  loadMoreRowRef,
}: CollaboratorsSectionProps) {
  const { t } = useTranslation();

  const [internalShown, setInternalShown] = useState(PAGE_SIZE);
  const [externalShown, setExternalShown] = useState(PAGE_SIZE);

  // Reset shown counts when the parent switches entities (items goes 0 → >0).
  const prevLengthRef = useRef(0);
  useEffect(() => {
    if (items.length > 0 && prevLengthRef.current === 0) {
      setInternalShown(PAGE_SIZE);
      setExternalShown(PAGE_SIZE);
    }
    prevLengthRef.current = items.length;
  }, [items.length]);

  const allInternalItems = items.filter((p) => p.is_internal !== false);
  const allExternalItems = internalOnly ? [] : items.filter((p) => p.is_internal === false);
  const visibleInternalItems = allInternalItems.slice(0, internalShown);
  const visibleExternalItems = allExternalItems.slice(0, externalShown);
  const showGroupLabels = allInternalItems.length > 0 && allExternalItems.length > 0;

  // Per-group "has more": unrevealed loaded items, or a live server cursor for
  // that group (each group is paged independently with PAGE_SIZE of its own kind).
  const internalHasMore =
    internalShown < allInternalItems.length || (internalServerHasMore ?? pagination.hasMore);
  const externalHasMore =
    externalShown < allExternalItems.length || (externalServerHasMore ?? pagination.hasMore);

  const handleLoadMoreInternal = async () => {
    setInternalShown(internalShown + PAGE_SIZE);
    if (allInternalItems.length > internalShown) return;
    if (onLoadMoreGroup && internalServerHasMore) {
      await onLoadMoreGroup("internal");
      return;
    }
    // Legacy combined pagination: lock the other group at its current visible
    // count so items arriving in the same combined page don't auto-reveal there.
    if (pagination.hasMore) {
      setExternalShown(visibleExternalItems.length);
      await onLoadMore();
    }
  };

  const handleLoadMoreExternal = async () => {
    setExternalShown(externalShown + PAGE_SIZE);
    if (allExternalItems.length > externalShown) return;
    if (onLoadMoreGroup && externalServerHasMore) {
      await onLoadMoreGroup("external");
      return;
    }
    if (pagination.hasMore) {
      setInternalShown(visibleInternalItems.length);
      await onLoadMore();
    }
  };

  const leadingContent = (
    <div className="right-panel-section-toolbar">
      <div
        className="right-panel-section-field"
        role="group"
        aria-label={t("rightPanel.sortCollaborators")}
      >
        <span>{t("rightPanel.sortCollaborators")}</span>
        <SelectControl
          detached
          value={peopleNameSort}
          onChange={(e) => onPeopleNameSortChange(e.target.value as NameSort)}
        >
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
          <option value="name_desc">{t("rightPanel.nameDesc")}</option>
          <option value="outputs_desc">{t("rightPanel.outputsDesc")}</option>
          <option value="shared_desc">{t("rightPanel.sharedDesc")}</option>
          <option value="recent_desc">{t("rightPanel.recentCollabDesc")}</option>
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
      title={t("rightPanel.collaborators")}
      icon={<IconPeople className="collapsible-card-icon-svg" />}
      totalCount={items.length}
      filteredCount={items.length}
      hasMore={pagination.hasMore}
      totalCountAuthoritative={totalCountAuthoritative}
      loading={pagination.loading}
      filterPending={filterPending}
      open={open}
      onOpenChange={onOpenChange}
      emptyMessage={t("rightPanel.emptyCollaborators")}
      noMatchMessage={t("rightPanel.noFilterMatches")}
      hasActiveFilter={!!nameFilter}
      leadingContent={leadingContent}
    >
      {allInternalItems.length > 0 && (
        <>
          {showGroupLabels && (
            <p className="collaborators-group-label">{t("rightPanel.internalCollaborators")}</p>
          )}
          <ul className="connection-list">
            {visibleInternalItems.map((p) => (
              <li key={p.author_id}>
                <PersonItem person={p} onSelectEntity={onSelectEntity} />
              </li>
            ))}
          </ul>
          {internalHasMore && (
            <div
              className="load-more-row"
              ref={allExternalItems.length === 0 ? loadMoreRowRef : undefined}
            >
              <button
                type="button"
                className="btn btn--md btn--block"
                onClick={handleLoadMoreInternal}
                disabled={pagination.loading}
              >
                {pagination.loading ? t("rightPanel.loadingMore") : t("rightPanel.loadMore")}
              </button>
            </div>
          )}
        </>
      )}
      {allExternalItems.length > 0 && (
        <>
          {showGroupLabels && (
            <p className="collaborators-group-label">{t("rightPanel.externalCollaborators")}</p>
          )}
          <ul className="connection-list">
            {visibleExternalItems.map((p) => (
              <li key={p.author_id}>
                <PersonItem person={p} onSelectEntity={onSelectEntity} />
              </li>
            ))}
          </ul>
          {externalHasMore && (
            <div className="load-more-row" ref={loadMoreRowRef}>
              <button
                type="button"
                className="btn btn--md btn--block"
                onClick={handleLoadMoreExternal}
                disabled={pagination.loading}
              >
                {pagination.loading ? t("rightPanel.loadingMore") : t("rightPanel.loadMore")}
              </button>
            </div>
          )}
        </>
      )}
    </CollapsibleCard>
  );
}

export default CollaboratorsSection;
