// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useEffect, useRef, useState } from "react";
import type {
  EntitySuggestion,
  NameSort,
  PublicationsSort,
} from "../../types/types";
import {
  DEFAULT_CONNECTIONS_SORTS,
  SEARCH_FILTER_DEBOUNCE_MS,
  defaultSectionOpen,
} from "./constants";
import { useConnectionsData } from "./hooks/useConnectionsData";
import { usePublicationYearFilter } from "./hooks/usePublicationYearFilter";
import { getEntityKey } from "./rightPanelUtils";
import EntityHeader from "./parts/EntityHeader";
import PersonInfoCard from "./PersonInfoCard";
import { usePersonInfo } from "../../hooks/usePersonInfo";
import {
  ErrorPanel,
  LoadingSkeleton,
  PlaceholderPanel,
} from "./parts/PanelStates";
import PeopleSection from "./parts/PeopleSection";
import CollaboratorsSection from "./parts/CollaboratorsSection";
import OrgExternalCollaboratorsSection from "./parts/OrgExternalCollaboratorsSection";
import PublicationsSection from "./parts/PublicationsSection";
import OrganizationsSection from "./parts/OrganizationsSection";
import "./RightPanel.css";

interface RightPanelProps {
  selectedEntity: EntitySuggestion | null;
  onEntitySelect: (e: React.MouseEvent, entity: EntitySuggestion) => void;
  // Lets the parent (Entity page) forward the current year filter into the pipeline
  // request so HyDE retrieval sees the same publications the user is viewing.
  onPublicationYearFilterChange?: (
    from: number | undefined,
    to: number | undefined,
  ) => void;
}

/**
 * Connections side panel with paginated sections, local filtering, and eager
 * next-page prefetching for snappy load-more.
 *
 * It orchestrates initial bulk loads, per-section load-more flows, and selection
 * callbacks for navigating to related entities.
 */
const RightPanel = ({
  selectedEntity,
  onEntitySelect,
  onPublicationYearFilterChange,
}: RightPanelProps) => {
  const [peopleNameSort, setPeopleNameSort] = useState<NameSort>(
    DEFAULT_CONNECTIONS_SORTS.people,
  );
  const [organizationsNameSort, setOrganizationsNameSort] = useState<NameSort>(
    DEFAULT_CONNECTIONS_SORTS.organizations,
  );
  const [publicationsSort, setPublicationsSort] = useState<PublicationsSort>(
    DEFAULT_CONNECTIONS_SORTS.publications,
  );
  const [sectionOpen, setSectionOpen] = useState(() => ({
    ...defaultSectionOpen,
  }));
  const [peopleSearch, setPeopleSearch] = useState("");
  const [organizationsSearch, setOrganizationsSearch] = useState("");
  const [publicationsTitleFilter, setPublicationsTitleFilter] = useState("");
  const [publicationsCategoryFilter, setPublicationsCategoryFilter] =
    useState("");

  // Debounced values sent to the API — updated after the user stops typing.
  const [debouncedPeopleSearch, setDebouncedPeopleSearch] = useState("");
  const [debouncedOrganizationsSearch, setDebouncedOrganizationsSearch] = useState("");
  const [debouncedTitleFilter, setDebouncedTitleFilter] = useState("");

  const debounceTimers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});
  const debounce = (key: string, value: string, setter: (v: string) => void) => {
    clearTimeout(debounceTimers.current[key]);
    // Trigger immediately for ≤1 character so single-letter searches feel instant.
    if (value.length <= 1) {
      setter(value);
    } else {
      debounceTimers.current[key] = setTimeout(() => setter(value), SEARCH_FILTER_DEBOUNCE_MS);
    }
  };

  const personInfo = usePersonInfo(selectedEntity);

  useEffect(() => {
    if (!selectedEntity) return;
    setSectionOpen({ ...defaultSectionOpen });
    setPeopleNameSort(DEFAULT_CONNECTIONS_SORTS.people);
    setOrganizationsNameSort(DEFAULT_CONNECTIONS_SORTS.organizations);
    setPublicationsSort(DEFAULT_CONNECTIONS_SORTS.publications);
    setPeopleSearch("");
    setOrganizationsSearch("");
    setPublicationsTitleFilter("");
    setPublicationsCategoryFilter("");
    setDebouncedPeopleSearch("");
    setDebouncedOrganizationsSearch("");
    setDebouncedTitleFilter("");
  }, [selectedEntity]);

  const yearFilter = usePublicationYearFilter({
    selectedEntity,
    onChange: onPublicationYearFilterChange,
  });

  const data = useConnectionsData({
    selectedEntity,
    peopleNameSort,
    publicationsSort,
    organizationsNameSort,
    publicationYearFrom: yearFilter.publicationYearFrom,
    publicationYearTo: yearFilter.publicationYearTo,
    peopleNameFilter: debouncedPeopleSearch,
    publicationsTitleFilter: debouncedTitleFilter,
    organizationsNameFilter: debouncedOrganizationsSearch,
  });

  const selectEntity = (e: React.MouseEvent, entity: EntitySuggestion) => {
    onEntitySelect(e, entity);
  };

  const setOpen = (key: keyof typeof defaultSectionOpen) => (open: boolean) => {
    setSectionOpen((prev) => ({ ...prev, [key]: open }));
  };

  if (!selectedEntity) return <PlaceholderPanel />;
  // Loading is now per-section: the hook seeds an empty connections shell on
  // entity-switch so the panel chrome paints immediately and each section fills
  // in (with its own skeleton) as its parallel fetch resolves. The global
  // LoadingSkeleton gate is reserved for legacy fall-through cases.
  if (data.loading && !data.connections) return <LoadingSkeleton />;
  if (data.error)
    return <ErrorPanel message={data.error.message} onRetry={data.retry} />;
  if (!data.connections) return null;

  const isOrganization = data.connections.entity_type === "organization";
  const peopleAuthoritativeCount = isOrganization
    ? data.sectionCounts.members
    : data.sectionCounts.collaborators;

  // True while the user has typed a new filter that hasn't been sent to the API yet
  // (debounce is pending). Lets sections show a skeleton instead of stale results.
  const peopleFilterPending = peopleSearch !== debouncedPeopleSearch;
  const organizationsFilterPending = organizationsSearch !== debouncedOrganizationsSearch;
  const publicationsFilterPending = publicationsTitleFilter !== debouncedTitleFilter;

  return (
    <aside className="right-panel">
      <div className="right-panel__body">
        <EntityHeader
          entityType={data.connections.entity_type}
          entityLabel={selectedEntity.label}
        />

        {selectedEntity.type === "person" && <PersonInfoCard info={personInfo} />}

        {isOrganization ? (
          <PeopleSection
            isOrganization={true}
            items={data.peopleItems}
            pagination={data.pagination.people}
            totalCountAuthoritative={peopleAuthoritativeCount}
            open={sectionOpen.people}
            onOpenChange={setOpen("people")}
            peopleNameSort={peopleNameSort}
            onPeopleNameSortChange={setPeopleNameSort}
            nameFilter={peopleSearch}
            onNameFilterChange={(v) => {
              setPeopleSearch(v);
              debounce("people", v, setDebouncedPeopleSearch);
            }}
            filterPending={peopleFilterPending}
            onLoadMore={data.onLoadMorePeople}
            onSelectEntity={selectEntity}
            loadMoreRowRef={data.loadMorePeopleRowRef}
          />
        ) : (
          <CollaboratorsSection
            items={data.peopleItems}
            pagination={data.pagination.people}
            totalCountAuthoritative={peopleAuthoritativeCount}
            open={sectionOpen.people}
            onOpenChange={setOpen("people")}
            peopleNameSort={peopleNameSort}
            onPeopleNameSortChange={setPeopleNameSort}
            nameFilter={peopleSearch}
            onNameFilterChange={(v) => {
              setPeopleSearch(v);
              debounce("people", v, setDebouncedPeopleSearch);
            }}
            filterPending={peopleFilterPending}
            onLoadMore={data.onLoadMorePeople}
            internalHasMore={data.splitCursors.collaborators.internal != null}
            externalHasMore={data.splitCursors.collaborators.external != null}
            onLoadMoreGroup={(group) => data.onLoadMoreGroup("collaborators", group)}
            internalOnly={personInfo != null && !personInfo.is_uu}
            onSelectEntity={selectEntity}
            loadMoreRowRef={data.loadMorePeopleRowRef}
          />
        )}

        {isOrganization && (
          <OrgExternalCollaboratorsSection
            items={data.connections.collaborators}
            loading={data.loading}
            open={sectionOpen.externalCollaborators}
            onOpenChange={setOpen("externalCollaborators")}
          />
        )}

      <PublicationsSection
        entityKey={getEntityKey(selectedEntity)}
        publications={data.connections.publications}
        pagination={data.pagination.publications}
        totalCountAuthoritative={data.sectionCounts.publications}
        open={sectionOpen.publications}
        onOpenChange={setOpen("publications")}
        publicationsSort={publicationsSort}
        onPublicationsSortChange={setPublicationsSort}
        titleFilter={publicationsTitleFilter}
        onTitleFilterChange={(v) => {
          setPublicationsTitleFilter(v);
          debounce("publications", v, setDebouncedTitleFilter);
        }}
        filterPending={publicationsFilterPending}
        categoryFilter={publicationsCategoryFilter}
        onCategoryFilterChange={setPublicationsCategoryFilter}
        pubYearFromRaw={yearFilter.pubYearFromRaw}
        pubYearToRaw={yearFilter.pubYearToRaw}
        parsedYearFrom={yearFilter.parsedYearFrom}
        parsedYearTo={yearFilter.parsedYearTo}
        maxPublicationYear={yearFilter.maxPublicationYear}
        onPubYearFromChange={yearFilter.handlePubYearFromChange}
        onPubYearToChange={yearFilter.handlePubYearToChange}
        onPubYearKeyDown={yearFilter.handlePubYearKeyDown}
        onPubYearSpinnerMouseDown={yearFilter.handlePubYearSpinnerMouseDown}
        onLoadMore={data.onLoadMorePublications}
        loadMoreRowRef={data.loadMorePublicationsRowRef}
      />

      <OrganizationsSection
        organizations={data.connections.organizations}
        pagination={data.pagination.organizations}
        totalCountAuthoritative={data.sectionCounts.organizations}
        open={sectionOpen.organizations}
        onOpenChange={setOpen("organizations")}
        organizationsNameSort={organizationsNameSort}
        onOrganizationsNameSortChange={setOrganizationsNameSort}
        nameFilter={organizationsSearch}
        onNameFilterChange={(v) => {
          setOrganizationsSearch(v);
          debounce("organizations", v, setDebouncedOrganizationsSearch);
        }}
        filterPending={organizationsFilterPending}
        onLoadMore={data.onLoadMoreOrganizations}
        internalHasMore={data.splitCursors.organizations.internal != null}
        externalHasMore={data.splitCursors.organizations.external != null}
        onLoadMoreGroup={(group) => data.onLoadMoreGroup("organizations", group)}
        onSelectEntity={selectEntity}
        loadMoreRowRef={data.loadMoreOrganizationsRowRef}
      />

      </div>
    </aside>
  );
};

export default RightPanel;
