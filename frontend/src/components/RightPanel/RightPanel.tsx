// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import type {
  EntitySuggestion,
  ConnectionsResponse,
  PublicationVersion,
  CollaboratorsPageResponse,
  MembersPageResponse,
  OrganizationsPageResponse,
  PublicationsPageResponse,
  NameSort,
  PublicationsSort,
} from "../../types/types";
import {
  fetchConnections,
  fetchCollaboratorsPage,
  fetchPublicationsPage,
  fetchOrganizationsPage,
  fetchMembersPage,
} from "../../api";
import CollapsibleCard from "./CollapsibleCard";
import {
  IconCopy,
  IconExternalLink,
  IconOrganization,
  IconPerson,
} from "../../assets/icons";
import {
  clampPublicationYearInput,
  parsePublicationFilterYearInput,
  parseYearInput,
} from "./rightPanelUtils";
import ExpandableTruncatedText from "../common/ExpandableTruncatedText";
import "./RightPanel.css";

const PAGE_SIZE = 10;
/** Start prefetch when the load-more row is this far inside/near the viewport (IntersectionObserver). */
const LOAD_MORE_PREFETCH_ROOT_MARGIN = "100px";
/** Delay before applied year bounds trigger API refetch (ms). */
const PUBLICATION_YEAR_FILTER_DEBOUNCE_MS = 400;

/** Must stay aligned with the reset state when `selectedEntity` changes. */
const DEFAULT_CONNECTIONS_SORTS = {
  people: "name_asc",
  publications: "year_desc",
  organizations: "name_asc",
} as const satisfies {
  people: NameSort;
  publications: PublicationsSort;
  organizations: NameSort;
};
const getEntityKey = (entity: { id: string; type: string }) =>
  `${entity.type}:${entity.id}`;
const getErrorMessage = (error: unknown): string | null => {
  if (error instanceof Error && error.message) return error.message;
  return null;
};
type LoadError = { message: string | null };

type CursorSetter = (cursor: string | null) => void;
type BoolSetter = (value: boolean) => void;
type SectionKey = "people" | "publications" | "organizations";
type SectionState = {
  nextCursor: string | null;
  hasMore: boolean;
  loading: boolean;
};

const createInitialPagination = (): Record<SectionKey, SectionState> => ({
  people: { nextCursor: null, hasMore: false, loading: false },
  publications: { nextCursor: null, hasMore: false, loading: false },
  organizations: { nextCursor: null, hasMore: false, loading: false },
});

type PrefetchSlots = {
  people: {
    key: string;
    promise: Promise<CollaboratorsPageResponse | MembersPageResponse>;
  } | null;
  publications: {
    key: string;
    promise: Promise<PublicationsPageResponse>;
  } | null;
  organizations: {
    key: string;
    promise: Promise<OrganizationsPageResponse>;
  } | null;
};

const emptyPrefetchSlots = (): PrefetchSlots => ({
  people: null,
  publications: null,
  organizations: null,
});

/**
 * Creates a cache key for collaborator/member prefetch requests.
 *
 * Includes entity identity, list kind, cursor, and active sort so stale prefetch
 * results are never reused after sort/entity changes.
 */
function buildPeoplePrefetchKey(
  entityKey: string,
  listKind: "members" | "collaborators",
  cursor: string,
  sort: NameSort,
): string {
  return `${entityKey}|people|${listKind}|${cursor}|${sort}`;
}

/**
 * Creates a cache key for publications prefetch requests.
 *
 * Year bounds are part of the key because they materially change result contents.
 */
function buildPublicationsPrefetchKey(
  entityKey: string,
  cursor: string,
  sort: PublicationsSort,
  yearFrom: number | undefined,
  yearTo: number | undefined,
): string {
  return `${entityKey}|publications|${cursor}|${sort}|${yearFrom ?? ""}|${yearTo ?? ""}`;
}

/**
 * Creates a cache key for organization prefetch requests.
 */
function buildOrganizationsPrefetchKey(
  entityKey: string,
  cursor: string,
  sort: NameSort,
): string {
  return `${entityKey}|organizations|${cursor}|${sort}`;
}

const defaultSectionOpen = {
  people: false,
  publications: false,
  organizations: false,
  mentionedEntities: true,
};

type SectionOptionsPanelProps = {
  summary: string;
  children: ReactNode;
  className?: string;
};

/**
 * Generic collapsible container for per-section controls (sort/filter options).
 */
function SectionOptionsPanel({
  summary,
  children,
  className,
}: SectionOptionsPanelProps) {
  const rootClass = className
    ? `right-panel-section-options ${className}`
    : "right-panel-section-options";
  return (
    <details className={rootClass}>
      <summary className="right-panel-section-options-summary">
        {summary}
      </summary>
      <div className="right-panel-section-options-body">{children}</div>
    </details>
  );
}

/**
 * DOI row with copy/open actions and short-lived copied feedback state.
 */
function DoiRow({ doi }: { doi: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const href = `https://doi.org/${doi}`;

  useEffect(() => {
    if (!copied) return;
    const id = window.setTimeout(() => setCopied(false), 2000);
    return () => window.clearTimeout(id);
  }, [copied]);

  const handleCopy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(doi);
      setCopied(true);
    } catch {
      /* ignore */
    }
  }, [doi]);

  return (
    <div className="doi-row">
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="version-doi"
      >
        {doi}
      </a>
      <div className="doi-actions">
        <button
          type="button"
          className="doi-icon-btn"
          onClick={handleCopy}
          aria-label={t("rightPanel.copyDoi")}
          title={t("rightPanel.copyDoi")}
        >
          <IconCopy />
        </button>
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="doi-icon-btn"
          aria-label={t("rightPanel.openDoiNewTab")}
          title={t("rightPanel.openDoiNewTab")}
        >
          <IconExternalLink />
        </a>
      </div>
      {copied ? (
        <span className="doi-copied" role="status">
          {t("rightPanel.doiCopied")}
        </span>
      ) : null}
    </div>
  );
}

function PublicationItem({
  pub,
}: {
  pub: ConnectionsResponse["publications"][number];
}) {
  const { t } = useTranslation();
  const versions = pub.versions;
  const hasVersions = versions != null && versions.length > 1;
  const publicationTitle = pub.title ?? pub.doi;

  return (
    <li className="connection-item publication">
      <div className="publication-info">
        <ExpandableTruncatedText
          className="publication-title"
          text={publicationTitle}
          lines={2}
          expandLabel={t("rightPanel.showFullName")}
          collapseLabel={t("rightPanel.hideFullName")}
        />
        <span className="publication-meta">
          {[pub.year, pub.category].filter(Boolean).join(" · ")}
        </span>
        {hasVersions ? (
          <details className="versions-card">
            <summary className="versions-card-header">
              <span>
                {t("rightPanel.versions", { count: versions.length })}
              </span>
              <span className="collapsible-card-count">{versions.length}</span>
            </summary>
            <ul className="versions-list">
              {versions.map((v: PublicationVersion) => (
                <li key={v.doi} className="version-item">
                  <DoiRow doi={v.doi} />
                  <span className="publication-meta">
                    {[v.year, v.category].filter(Boolean).join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        ) : (
          <DoiRow doi={pub.doi} />
        )}
      </div>
    </li>
  );
}

interface RightPanelProps {
  selectedEntity: EntitySuggestion | null;
  onEntitySelect: (entity: EntitySuggestion) => void;
  mentionedEntities: EntitySuggestion[];
  hasResponse: boolean;
  // Lets the parent (Entity page) forward the current year filter into the pipeline
  // request so HyDE retrieval sees the same publications the user is viewing.
  onPublicationYearFilterChange?: (from: number | undefined, to: number | undefined) => void;
}

/**
 * Connections side panel with paginated sections, local filtering, and prefetching.
 *
 * It orchestrates initial bulk loads, per-section load-more flows, and selection
 * callbacks for navigating to related entities.
 */
const RightPanel = ({
  selectedEntity,
  onEntitySelect,
  mentionedEntities,
  hasResponse,
  onPublicationYearFilterChange,
}: RightPanelProps) => {
  const { t } = useTranslation();
  const [connections, setConnections] = useState<ConnectionsResponse | null>(
    null,
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<LoadError | null>(null);
  const [pagination, setPagination] = useState<
    Record<SectionKey, SectionState>
  >(createInitialPagination);
  const [fetchNonce, setFetchNonce] = useState(0);
  const [pubYearFromRaw, setPubYearFromRaw] = useState("");
  const [pubYearToRaw, setPubYearToRaw] = useState("");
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
  /**
   * Latest sort choices for the initial `/connections/entity` request (updated each render).
   * Used so retry (`fetchNonce`) respects current sorts without listing them in the effect deps.
   */
  const connectionSortsRef = useRef<{
    people: NameSort;
    publications: PublicationsSort;
    organizations: NameSort;
  }>({
    people: DEFAULT_CONNECTIONS_SORTS.people,
    publications: DEFAULT_CONNECTIONS_SORTS.publications,
    organizations: DEFAULT_CONNECTIONS_SORTS.organizations,
  });
  connectionSortsRef.current = {
    people: peopleNameSort,
    publications: publicationsSort,
    organizations: organizationsNameSort,
  };
  /**
   * Entity key refs — do not merge into one:
   * - `lastFetchedEntityKeyRef` is set at the start of the fetch effect (entity-switch vs retry year filters).
   * - `lastEntityKeyRef` is set in the sort effect; updating it from the fetch effect first would break sort reset.
   */
  const lastEntityKeyRef = useRef<string | null>(null);
  const lastFetchedEntityKeyRef = useRef<string | null>(null);
  const lastSortRef = useRef<{
    people: NameSort;
    publications: PublicationsSort;
    organizations: NameSort;
  }>({
    people: DEFAULT_CONNECTIONS_SORTS.people,
    publications: DEFAULT_CONNECTIONS_SORTS.publications,
    organizations: DEFAULT_CONNECTIONS_SORTS.organizations,
  });
  const lastPublicationYearRef = useRef<{
    from: number | undefined;
    to: number | undefined;
  }>({
    from: undefined,
    to: undefined,
  });
  /** Latest parsed year bounds for retry (`fetchNonce`) without re-running the effect on every keystroke. */
  const publicationYearFiltersRef = useRef<{
    from: number | undefined;
    to: number | undefined;
  }>({ from: undefined, to: undefined });

  const prefetchSlotsRef = useRef<PrefetchSlots>(emptyPrefetchSlots());
  const loadMorePeopleRowRef = useRef<HTMLDivElement | null>(null);
  const loadMorePublicationsRowRef = useRef<HTMLDivElement | null>(null);
  const loadMoreOrganizationsRowRef = useRef<HTMLDivElement | null>(null);

  const selectEntity = (entity: EntitySuggestion) => {
    onEntitySelect(entity);
  };

  const updateSection = (section: SectionKey, patch: Partial<SectionState>) => {
    setPagination((prev) => ({
      ...prev,
      [section]: { ...prev[section], ...patch },
    }));
  };
  const parsedYearFrom = parsePublicationFilterYearInput(pubYearFromRaw);
  const parsedYearTo = parsePublicationFilterYearInput(pubYearToRaw);

  const [publicationYearFrom, setPublicationYearFrom] = useState<
    number | undefined
  >(undefined);
  const [publicationYearTo, setPublicationYearTo] = useState<
    number | undefined
  >(undefined);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setPublicationYearFrom(parsedYearFrom);
      setPublicationYearTo(parsedYearTo);
    }, PUBLICATION_YEAR_FILTER_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [parsedYearFrom, parsedYearTo]);

  useEffect(() => {
    publicationYearFiltersRef.current = {
      from: publicationYearFrom,
      to: publicationYearTo,
    };
    onPublicationYearFilterChange?.(publicationYearFrom, publicationYearTo);
  }, [publicationYearFrom, publicationYearTo, onPublicationYearFilterChange]);

  const handleEntityKeyDown = (
    e: KeyboardEvent<HTMLLIElement>,
    entity: EntitySuggestion,
  ) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selectEntity(entity);
    }
  };

  useEffect(() => {
    if (!selectedEntity) {
      setConnections(null);
      setError(null);
      setPagination(createInitialPagination());
      setLoading(false);
      lastFetchedEntityKeyRef.current = null;
      prefetchSlotsRef.current = emptyPrefetchSlots();
      return;
    }
    setConnections(null);
    setSectionOpen({ ...defaultSectionOpen });
    setPubYearFromRaw("");
    setPubYearToRaw("");
    setPublicationYearFrom(undefined);
    setPublicationYearTo(undefined);
    setPeopleNameSort(DEFAULT_CONNECTIONS_SORTS.people);
    setOrganizationsNameSort(DEFAULT_CONNECTIONS_SORTS.organizations);
    setPublicationsSort(DEFAULT_CONNECTIONS_SORTS.publications);
    prefetchSlotsRef.current = emptyPrefetchSlots();
  }, [selectedEntity]);

  useEffect(() => {
    if (!selectedEntity) return;

    prefetchSlotsRef.current = emptyPrefetchSlots();
    const entityKey = getEntityKey(selectedEntity);
    const entityChangedForInitialLoad =
      lastFetchedEntityKeyRef.current !== entityKey;
    lastFetchedEntityKeyRef.current = entityKey;

    const yearFilters = entityChangedForInitialLoad
      ? { publicationYearFrom: undefined, publicationYearTo: undefined }
      : {
          publicationYearFrom: publicationYearFiltersRef.current.from,
          publicationYearTo: publicationYearFiltersRef.current.to,
        };

    let cancelled = false;
    setLoading(true);
    setError(null);

    const sorts = connectionSortsRef.current;
    fetchConnections(
      selectedEntity,
      PAGE_SIZE,
      {
        sortCollaborators: sorts.people,
        sortPublications: sorts.publications,
        sortOrganizations: sorts.organizations,
        sortMembers: sorts.people,
      },
      yearFilters,
    )
      .then((data) => {
        if (cancelled) return;
        setConnections(data);
        const isOrganization = data.entity_type === "organization";
        setPagination({
          people: {
            loading: false,
            hasMore: isOrganization
              ? data.members_cursor != null
              : data.collaborators_cursor != null,
            nextCursor: isOrganization
              ? data.members_cursor
              : data.collaborators_cursor,
          },
          publications: {
            loading: false,
            hasMore: data.publications_cursor != null,
            nextCursor: data.publications_cursor,
          },
          organizations: {
            loading: false,
            hasMore: data.organizations_cursor != null,
            nextCursor: data.organizations_cursor,
          },
        });
      })
      .catch((err) => {
        if (!cancelled) setError({ message: getErrorMessage(err) });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedEntity, fetchNonce]);

  const mergeIfCurrent = useCallback(
    (
      requestKey: string,
      updater: (prev: ConnectionsResponse) => ConnectionsResponse,
    ) => {
      setConnections((prev) => {
        if (
          !prev ||
          getEntityKey({ id: prev.entity_id, type: prev.entity_type }) !==
            requestKey
        ) {
          return prev;
        }
        return updater(prev);
      });
    },
    [],
  );

  const refetchSection = useCallback(
    async (sectionKey: SectionKey): Promise<void> => {
      if (!selectedEntity) return;
      prefetchSlotsRef.current[sectionKey] = null;
      const requestEntityKey = getEntityKey(selectedEntity);
      updateSection(sectionKey, { loading: true });
      setError(null);
      try {
        switch (sectionKey) {
          case "people": {
            if (selectedEntity.type === "organization") {
              const page = await fetchMembersPage(
                selectedEntity,
                PAGE_SIZE,
                null,
                peopleNameSort,
              );
              mergeIfCurrent(requestEntityKey, (prev) => ({
                ...prev,
                members: page.members,
              }));
              updateSection("people", {
                hasMore: page.cursor != null,
                nextCursor: page.cursor,
              });
            } else {
              const page = await fetchCollaboratorsPage(
                selectedEntity,
                PAGE_SIZE,
                null,
                peopleNameSort,
              );
              mergeIfCurrent(requestEntityKey, (prev) => ({
                ...prev,
                collaborators: page.collaborators,
              }));
              updateSection("people", {
                hasMore: page.cursor != null,
                nextCursor: page.cursor,
              });
            }
            return;
          }
          case "publications": {
            const page = await fetchPublicationsPage(
              selectedEntity,
              PAGE_SIZE,
              null,
              publicationsSort,
              publicationYearFrom,
              publicationYearTo,
            );
            mergeIfCurrent(requestEntityKey, (prev) => ({
              ...prev,
              publications: page.publications,
            }));
            updateSection("publications", {
              hasMore: page.cursor != null,
              nextCursor: page.cursor,
            });
            return;
          }
          case "organizations": {
            const page = await fetchOrganizationsPage(
              selectedEntity,
              PAGE_SIZE,
              null,
              organizationsNameSort,
            );
            mergeIfCurrent(requestEntityKey, (prev) => ({
              ...prev,
              organizations: page.organizations,
            }));
            updateSection("organizations", {
              hasMore: page.cursor != null,
              nextCursor: page.cursor,
            });
            return;
          }
          default:
            return;
        }
      } catch (err: unknown) {
        setError({ message: getErrorMessage(err) });
      } finally {
        updateSection(sectionKey, { loading: false });
      }
    },
    [
      selectedEntity,
      peopleNameSort,
      publicationsSort,
      organizationsNameSort,
      publicationYearFrom,
      publicationYearTo,
      mergeIfCurrent,
    ],
  );

  useEffect(() => {
    if (!selectedEntity || !connections) return;
    const entityKey = getEntityKey(selectedEntity);
    if (lastEntityKeyRef.current !== entityKey) {
      lastEntityKeyRef.current = entityKey;
      lastSortRef.current = {
        people: peopleNameSort,
        publications: publicationsSort,
        organizations: organizationsNameSort,
      };
      lastPublicationYearRef.current = {
        from: publicationYearFrom,
        to: publicationYearTo,
      };
      return;
    }

    if (lastSortRef.current.people !== peopleNameSort) {
      void refetchSection("people");
    }
    const publicationsOrYearChanged =
      lastSortRef.current.publications !== publicationsSort ||
      lastPublicationYearRef.current.from !== publicationYearFrom ||
      lastPublicationYearRef.current.to !== publicationYearTo;
    if (publicationsOrYearChanged) {
      void refetchSection("publications");
    }
    if (lastSortRef.current.organizations !== organizationsNameSort) {
      void refetchSection("organizations");
    }
    lastSortRef.current = {
      people: peopleNameSort,
      publications: publicationsSort,
      organizations: organizationsNameSort,
    };
    lastPublicationYearRef.current = {
      from: publicationYearFrom,
      to: publicationYearTo,
    };
  }, [
    selectedEntity,
    connections,
    peopleNameSort,
    publicationsSort,
    organizationsNameSort,
    publicationYearFrom,
    publicationYearTo,
    refetchSection,
  ]);

  const handleRetry = useCallback(() => {
    setFetchNonce((n) => n + 1);
  }, []);

  const setOpen = (key: keyof typeof defaultSectionOpen) => (open: boolean) => {
    setSectionOpen((prev) => ({ ...prev, [key]: open }));
  };

  const maxPublicationYear = new Date().getFullYear();

  const handlePubYearFromChange = useCallback(
    (e: ChangeEvent<HTMLInputElement>) => {
      const nextRaw = clampPublicationYearInput(
        e.target.value,
        maxPublicationYear,
      );
      const nextYearFrom = parsePublicationFilterYearInput(nextRaw);
      const currentYearTo = parsePublicationFilterYearInput(pubYearToRaw);

      if (
        nextYearFrom != null &&
        currentYearTo != null &&
        nextYearFrom > currentYearTo
      ) {
        setPubYearFromRaw(String(currentYearTo));
        return;
      }

      setPubYearFromRaw(nextRaw);
    },
    [maxPublicationYear, pubYearToRaw],
  );

  const handlePubYearToChange = useCallback(
    (e: ChangeEvent<HTMLInputElement>) => {
      const nextRaw = clampPublicationYearInput(
        e.target.value,
        maxPublicationYear,
      );
      const nextYearTo = parsePublicationFilterYearInput(nextRaw);
      const currentYearFrom = parsePublicationFilterYearInput(pubYearFromRaw);

      if (
        nextYearTo != null &&
        currentYearFrom != null &&
        nextYearTo < currentYearFrom
      ) {
        setPubYearToRaw(String(currentYearFrom));
        return;
      }

      setPubYearToRaw(nextRaw);
    },
    [maxPublicationYear, pubYearFromRaw],
  );

  const handlePubYearKeyDown = useCallback(
    (field: "from" | "to") => (e: KeyboardEvent<HTMLInputElement>) => {
      if (e.key !== "ArrowDown") return;

      const currentValue = field === "from" ? pubYearFromRaw : pubYearToRaw;
      if (parseYearInput(currentValue) !== 0) return;

      e.preventDefault();
      const nextValue = String(maxPublicationYear);
      if (field === "from") setPubYearFromRaw(nextValue);
      else setPubYearToRaw(nextValue);
    },
    [maxPublicationYear, pubYearFromRaw, pubYearToRaw],
  );

  const handlePubYearSpinnerMouseDown = useCallback(
    (field: "from" | "to") => (e: MouseEvent<HTMLInputElement>) => {
      const input = e.currentTarget;
      const currentValue = field === "from" ? pubYearFromRaw : pubYearToRaw;
      if (parseYearInput(currentValue) !== 0) return;

      const rect = input.getBoundingClientRect();
      const spinnerZoneWidth = 24;
      const clickedSpinner = e.clientX >= rect.right - spinnerZoneWidth;
      const clickedDownControl = e.clientY >= rect.top + rect.height / 2;

      if (!clickedSpinner || !clickedDownControl) return;

      e.preventDefault();
      const nextValue = String(maxPublicationYear);
      if (field === "from") setPubYearFromRaw(nextValue);
      else setPubYearToRaw(nextValue);
    },
    [maxPublicationYear, pubYearFromRaw, pubYearToRaw],
  );

  const peopleItems = useMemo(() => {
    if (!connections) return [];
    return connections.entity_type === "organization"
      ? connections.members
      : connections.collaborators;
  }, [connections]);

  const loadMoreConnections = async <
    TPage extends { cursor: string | null },
  >(args: {
    sectionKey: SectionKey;
    prefetchKey: string;
    hasMore: boolean;
    loading: boolean;
    cursor: string | null;
    setLoading: BoolSetter;
    setHasMore: BoolSetter;
    setCursor: CursorSetter;
    fetchPage: (
      entity: EntitySuggestion,
      cursor: string | null,
    ) => Promise<TPage>;
    merge: (prev: ConnectionsResponse, page: TPage) => ConnectionsResponse;
  }) => {
    if (!selectedEntity || args.loading || !args.hasMore) return;
    const requestEntityKey = getEntityKey(selectedEntity);
    args.setLoading(true);
    setError(null);
    try {
      const slot = prefetchSlotsRef.current[args.sectionKey];
      const usePrefetch = slot != null && slot.key === args.prefetchKey;
      let page: TPage;
      if (usePrefetch) {
        page = (await slot.promise) as unknown as TPage;
        if (
          prefetchSlotsRef.current[args.sectionKey]?.key === args.prefetchKey
        ) {
          prefetchSlotsRef.current[args.sectionKey] = null;
        }
      } else {
        page = await args.fetchPage(selectedEntity, args.cursor);
      }
      mergeIfCurrent(requestEntityKey, (prev) => args.merge(prev, page));
      args.setHasMore(page.cursor != null);
      args.setCursor(page.cursor);
    } catch (err: unknown) {
      setError({ message: getErrorMessage(err) });
    } finally {
      args.setLoading(false);
    }
  };

  const handleLoadMorePrefetchHint = useCallback(
    (sectionKey: SectionKey) => {
      if (!selectedEntity || !connections) return;
      const entityKey = getEntityKey(selectedEntity);
      const section = pagination[sectionKey];
      if (!section.hasMore || section.loading) return;
      const cursor = section.nextCursor;
      if (cursor == null) return;

      switch (sectionKey) {
        case "people": {
          const isOrg = selectedEntity.type === "organization";
          const listKind = isOrg ? "members" : "collaborators";
          const key = buildPeoplePrefetchKey(
            entityKey,
            listKind,
            cursor,
            peopleNameSort,
          );
          if (prefetchSlotsRef.current.people?.key === key) return;
          const promise = isOrg
            ? fetchMembersPage(
                selectedEntity,
                PAGE_SIZE,
                cursor,
                peopleNameSort,
              )
            : fetchCollaboratorsPage(
                selectedEntity,
                PAGE_SIZE,
                cursor,
                peopleNameSort,
              );
          prefetchSlotsRef.current.people = { key, promise };
          promise.catch(() => {
            if (prefetchSlotsRef.current.people?.key === key) {
              prefetchSlotsRef.current.people = null;
            }
          });
          return;
        }
        case "publications": {
          const key = buildPublicationsPrefetchKey(
            entityKey,
            cursor,
            publicationsSort,
            publicationYearFrom,
            publicationYearTo,
          );
          if (prefetchSlotsRef.current.publications?.key === key) return;
          const promise = fetchPublicationsPage(
            selectedEntity,
            PAGE_SIZE,
            cursor,
            publicationsSort,
            publicationYearFrom,
            publicationYearTo,
          );
          prefetchSlotsRef.current.publications = { key, promise };
          promise.catch(() => {
            if (prefetchSlotsRef.current.publications?.key === key) {
              prefetchSlotsRef.current.publications = null;
            }
          });
          return;
        }
        case "organizations": {
          const key = buildOrganizationsPrefetchKey(
            entityKey,
            cursor,
            organizationsNameSort,
          );
          if (prefetchSlotsRef.current.organizations?.key === key) return;
          const promise = fetchOrganizationsPage(
            selectedEntity,
            PAGE_SIZE,
            cursor,
            organizationsNameSort,
          );
          prefetchSlotsRef.current.organizations = { key, promise };
          promise.catch(() => {
            if (prefetchSlotsRef.current.organizations?.key === key) {
              prefetchSlotsRef.current.organizations = null;
            }
          });
          return;
        }
        default:
          return;
      }
    },
    [
      selectedEntity,
      connections,
      pagination,
      peopleNameSort,
      publicationsSort,
      organizationsNameSort,
      publicationYearFrom,
      publicationYearTo,
    ],
  );

  useEffect(() => {
    if (!connections || !selectedEntity) return;

    const observerOptions: IntersectionObserverInit = {
      root: null,
      rootMargin: LOAD_MORE_PREFETCH_ROOT_MARGIN,
      threshold: 0,
    };

    const observers: IntersectionObserver[] = [];

    const watchRow = (
      el: Element | null,
      sectionKey: SectionKey,
      sectionIsOpen: boolean,
      hasMore: boolean,
    ) => {
      if (!el || !sectionIsOpen || !hasMore) return;
      const observer = new IntersectionObserver((entries) => {
        if (!entries[0]?.isIntersecting) return;
        handleLoadMorePrefetchHint(sectionKey);
      }, observerOptions);
      observer.observe(el);
      observers.push(observer);
    };

    watchRow(
      loadMorePeopleRowRef.current,
      "people",
      sectionOpen.people,
      pagination.people.hasMore,
    );
    watchRow(
      loadMorePublicationsRowRef.current,
      "publications",
      sectionOpen.publications,
      pagination.publications.hasMore,
    );
    watchRow(
      loadMoreOrganizationsRowRef.current,
      "organizations",
      sectionOpen.organizations,
      pagination.organizations.hasMore,
    );

    return () => {
      for (const o of observers) o.disconnect();
    };
  }, [
    connections,
    selectedEntity,
    sectionOpen.people,
    sectionOpen.publications,
    sectionOpen.organizations,
    pagination.people.hasMore,
    pagination.publications.hasMore,
    pagination.organizations.hasMore,
    pagination.people.nextCursor,
    pagination.publications.nextCursor,
    pagination.organizations.nextCursor,
    pagination.people.loading,
    pagination.publications.loading,
    pagination.organizations.loading,
    peopleNameSort,
    publicationsSort,
    organizationsNameSort,
    publicationYearFrom,
    publicationYearTo,
    handleLoadMorePrefetchHint,
  ]);

  const onLoadMore = async (sectionKey: SectionKey): Promise<void> => {
    if (!selectedEntity) return;
    const section = pagination[sectionKey];
    const entityKey = getEntityKey(selectedEntity);
    const cursor = section.nextCursor;
    const commonArgs = {
      sectionKey,
      hasMore: section.hasMore,
      loading: section.loading,
      cursor: section.nextCursor,
      setLoading: (value: boolean) =>
        updateSection(sectionKey, { loading: value }),
      setHasMore: (value: boolean) =>
        updateSection(sectionKey, { hasMore: value }),
      setCursor: (value: string | null) =>
        updateSection(sectionKey, { nextCursor: value }),
    };

    switch (sectionKey) {
      case "people":
        if (selectedEntity.type === "organization") {
          await loadMoreConnections<MembersPageResponse>({
            ...commonArgs,
            prefetchKey:
              cursor != null
                ? buildPeoplePrefetchKey(
                    entityKey,
                    "members",
                    cursor,
                    peopleNameSort,
                  )
                : "",
            fetchPage: (entity, c) =>
              fetchMembersPage(entity, PAGE_SIZE, c, peopleNameSort),
            merge: (prev, page) => ({
              ...prev,
              members: [...prev.members, ...page.members],
            }),
          });
        } else {
          await loadMoreConnections<CollaboratorsPageResponse>({
            ...commonArgs,
            prefetchKey:
              cursor != null
                ? buildPeoplePrefetchKey(
                    entityKey,
                    "collaborators",
                    cursor,
                    peopleNameSort,
                  )
                : "",
            fetchPage: (entity, c) =>
              fetchCollaboratorsPage(entity, PAGE_SIZE, c, peopleNameSort),
            merge: (prev, page) => ({
              ...prev,
              collaborators: [...prev.collaborators, ...page.collaborators],
            }),
          });
        }
        return;
      case "publications":
        await loadMoreConnections({
          ...commonArgs,
          prefetchKey:
            cursor != null
              ? buildPublicationsPrefetchKey(
                  entityKey,
                  cursor,
                  publicationsSort,
                  publicationYearFrom,
                  publicationYearTo,
                )
              : "",
          fetchPage: (entity, c) =>
            fetchPublicationsPage(
              entity,
              PAGE_SIZE,
              c,
              publicationsSort,
              publicationYearFrom,
              publicationYearTo,
            ),
          merge: (prev, page) => ({
            ...prev,
            publications: [...prev.publications, ...page.publications],
          }),
        });
        return;
      case "organizations":
        await loadMoreConnections({
          ...commonArgs,
          prefetchKey:
            cursor != null
              ? buildOrganizationsPrefetchKey(
                  entityKey,
                  cursor,
                  organizationsNameSort,
                )
              : "",
          fetchPage: (entity, c) =>
            fetchOrganizationsPage(entity, PAGE_SIZE, c, organizationsNameSort),
          merge: (prev, page) => ({
            ...prev,
            organizations: [...prev.organizations, ...page.organizations],
          }),
        });
        return;
      default:
        return;
    }
  };

  const onLoadMorePeople = async (): Promise<void> => onLoadMore("people");
  const onLoadMorePublications = async (): Promise<void> =>
    onLoadMore("publications");
  const onLoadMoreOrganizations = async (): Promise<void> =>
    onLoadMore("organizations");

  if (!selectedEntity) {
    return (
      <aside className="right-panel">
        <div className="placeholder-panel">
          <p>{t("rightPanel.selectEntity")}</p>
        </div>
      </aside>
    );
  }

  if (loading) {
    return (
      <aside
        className="right-panel"
        aria-busy="true"
        aria-label={t("rightPanel.loadingConnections")}
      >
        <div className="right-panel-skeleton">
          <div className="right-panel-skeleton-header">
            <div className="skeleton-block skeleton-chip" />
            <div className="skeleton-block skeleton-line-title" />
          </div>
          <div className="skeleton-block skeleton-line" />
          <div className="skeleton-block skeleton-line" />
          <div className="skeleton-block skeleton-line skeleton-line--short" />
          <div className="skeleton-block skeleton-card" />
          <div className="skeleton-block skeleton-card" />
        </div>
      </aside>
    );
  }

  if (error) {
    return (
      <aside className="right-panel">
        <div className="right-panel-error">
          <p>{t("rightPanel.loadFailed")}</p>
          {error.message ? (
            <p className="right-panel-error-detail">{error.message}</p>
          ) : null}
          <button
            type="button"
            className="right-panel-retry"
            onClick={handleRetry}
          >
            {t("rightPanel.retry")}
          </button>
        </div>
      </aside>
    );
  }

  if (!connections) return null;

  const entityTypeLabel =
    connections.entity_type === "organization"
      ? t("rightPanel.entityTypeOrganization")
      : t("rightPanel.entityTypePerson");

  const publicationFilterOptionsSummary = t(
    "rightPanel.publicationFilterOptions",
  );

  const isOrgPeopleList = connections.entity_type === "organization";
  const peopleListTitle = isOrgPeopleList
    ? t("rightPanel.members")
    : t("rightPanel.collaborators");
  const peopleEmptyMessage = isOrgPeopleList
    ? t("rightPanel.emptyMembers")
    : t("rightPanel.emptyCollaborators");
  const peopleSortLabel = isOrgPeopleList
    ? t("rightPanel.sortMembers")
    : t("rightPanel.sortCollaborators");

  const peopleLeading = (
    <div className="right-panel-section-toolbar">
      <label className="right-panel-section-field">
        <span>{peopleSortLabel}</span>
        <select
          className="right-panel-sort-select right-panel-sort-select--block"
          value={peopleNameSort}
          onChange={(e) => setPeopleNameSort(e.target.value as NameSort)}
        >
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
          <option value="name_desc">{t("rightPanel.nameDesc")}</option>
        </select>
      </label>
    </div>
  );

  const publicationsLeading = (
    <div className="right-panel-section-toolbar">
      <label className="right-panel-section-field">
        <span>{t("rightPanel.sortPublications")}</span>
        <select
          className="right-panel-sort-select right-panel-sort-select--block"
          value={publicationsSort}
          onChange={(e) =>
            setPublicationsSort(e.target.value as PublicationsSort)
          }
        >
          <option value="year_desc">{t("rightPanel.sortYearDesc")}</option>
          <option value="year_asc">{t("rightPanel.sortYearAsc")}</option>
          <option value="title_asc">{t("rightPanel.sortTitleAsc")}</option>
          <option value="title_desc">{t("rightPanel.sortTitleDesc")}</option>
        </select>
      </label>
      <SectionOptionsPanel summary={publicationFilterOptionsSummary}>
        <div className="right-panel-global-year-fields">
          <label className="right-panel-section-field right-panel-year-field-row">
            <span>{t("rightPanel.yearFrom")}</span>
            <input
              type="number"
              className="right-panel-toolbar-input right-panel-toolbar-input--grow"
              inputMode="numeric"
              placeholder="-"
              min={0}
              max={parsedYearTo ?? maxPublicationYear}
              value={pubYearFromRaw}
              onChange={handlePubYearFromChange}
              onKeyDown={handlePubYearKeyDown("from")}
              onMouseDown={handlePubYearSpinnerMouseDown("from")}
              aria-label={t("rightPanel.yearFrom")}
            />
          </label>
          <label className="right-panel-section-field right-panel-year-field-row">
            <span>{t("rightPanel.yearTo")}</span>
            <input
              type="number"
              className="right-panel-toolbar-input right-panel-toolbar-input--grow"
              inputMode="numeric"
              placeholder="-"
              min={parsedYearFrom ?? 0}
              max={maxPublicationYear}
              value={pubYearToRaw}
              onChange={handlePubYearToChange}
              onKeyDown={handlePubYearKeyDown("to")}
              onMouseDown={handlePubYearSpinnerMouseDown("to")}
              aria-label={t("rightPanel.yearTo")}
            />
          </label>
        </div>
      </SectionOptionsPanel>
    </div>
  );

  const organizationsLeading = (
    <div className="right-panel-section-toolbar">
      <label className="right-panel-section-field">
        <span>{t("rightPanel.sortOrganizations")}</span>
        <select
          className="right-panel-sort-select right-panel-sort-select--block"
          value={organizationsNameSort}
          onChange={(e) => setOrganizationsNameSort(e.target.value as NameSort)}
        >
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
          <option value="name_desc">{t("rightPanel.nameDesc")}</option>
        </select>
      </label>
    </div>
  );

  return (
    <aside className="right-panel">
      <div className="right-panel-sticky-top">
        <div className="right-panel-entity-header">
          <span
            className={`entity-type-pill ${connections.entity_type === "organization" ? "entity-type-pill--organization" : "entity-type-pill--person"}`}
          >
            {entityTypeLabel}
          </span>
          <h2 className="right-panel-entity-name">{selectedEntity.label}</h2>
          <p className="right-panel-subtitle">{t("rightPanel.title")}</p>
        </div>

      </div>

      <CollapsibleCard
        title={peopleListTitle}
        totalCount={peopleItems.length}
        filteredCount={peopleItems.length}
        hasMore={pagination.people.hasMore}
        open={sectionOpen.people}
        onOpenChange={setOpen("people")}
        emptyMessage={peopleEmptyMessage}
        noMatchMessage={t("rightPanel.noFilterMatches")}
        leadingContent={peopleLeading}
      >
        <ul className="connection-list">
          {peopleItems.map((p) => (
            <li
              key={p.author_id}
              className="connection-item person clickable"
              role="button"
              tabIndex={0}
              onClick={() =>
                selectEntity({ id: p.author_id, type: "person", label: p.name })
              }
              onKeyDown={(e) =>
                handleEntityKeyDown(e, {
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
            </li>
          ))}
        </ul>
        {pagination.people.hasMore && (
          <div className="load-more-row" ref={loadMorePeopleRowRef}>
            <button
              type="button"
              className="load-more-btn"
              onClick={onLoadMorePeople}
              disabled={pagination.people.loading}
            >
              {pagination.people.loading
                ? t("rightPanel.loadingMore")
                : t("rightPanel.loadMore")}
            </button>
          </div>
        )}
      </CollapsibleCard>

      <CollapsibleCard
        title={t("rightPanel.publications")}
        totalCount={connections.publications.length}
        filteredCount={connections.publications.length}
        hasMore={pagination.publications.hasMore}
        open={sectionOpen.publications}
        onOpenChange={setOpen("publications")}
        emptyMessage={t("rightPanel.emptyPublications")}
        noMatchMessage={t("rightPanel.noFilterMatches")}
        leadingContent={publicationsLeading}
      >
        <ul className="connection-list">
          {connections.publications.map((pub) => (
            <PublicationItem key={pub.doi} pub={pub} />
          ))}
        </ul>
        {pagination.publications.hasMore && (
          <div className="load-more-row" ref={loadMorePublicationsRowRef}>
            <button
              type="button"
              className="load-more-btn"
              onClick={onLoadMorePublications}
              disabled={pagination.publications.loading}
            >
              {pagination.publications.loading
                ? t("rightPanel.loadingMore")
                : t("rightPanel.loadMore")}
            </button>
          </div>
        )}
      </CollapsibleCard>

      <CollapsibleCard
        title={t("rightPanel.organizations")}
        totalCount={connections.organizations.length}
        filteredCount={connections.organizations.length}
        hasMore={pagination.organizations.hasMore}
        open={sectionOpen.organizations}
        onOpenChange={setOpen("organizations")}
        emptyMessage={t("rightPanel.emptyOrganizations")}
        noMatchMessage={t("rightPanel.noFilterMatches")}
        leadingContent={organizationsLeading}
      >
        <ul className="connection-list">
          {connections.organizations.map((org) => (
            <li
              key={org.organization_id}
              className="connection-item organization clickable"
              role="button"
              tabIndex={0}
              onClick={() =>
                selectEntity({
                  id: org.organization_id,
                  type: "organization",
                  label: org.name,
                })
              }
              onKeyDown={(e) =>
                handleEntityKeyDown(e, {
                  id: org.organization_id,
                  type: "organization",
                  label: org.name,
                })
              }
            >
              <span className="entity-type-badge organization" aria-hidden>
                <IconOrganization />
              </span>
              <ExpandableTruncatedText
                text={org.name}
                lines={2}
                expandLabel={t("rightPanel.showFullName")}
                collapseLabel={t("rightPanel.hideFullName")}
              />
            </li>
          ))}
        </ul>
        {pagination.organizations.hasMore && (
          <div className="load-more-row" ref={loadMoreOrganizationsRowRef}>
            <button
              type="button"
              className="load-more-btn"
              onClick={onLoadMoreOrganizations}
              disabled={pagination.organizations.loading}
            >
              {pagination.organizations.loading
                ? t("rightPanel.loadingMore")
                : t("rightPanel.loadMore")}
            </button>
          </div>
        )}
      </CollapsibleCard>

      {hasResponse && <CollapsibleCard
        title={t('rightPanel.mentionedEntities')}
        totalCount={mentionedEntities.length}
        filteredCount={mentionedEntities.length}
        hasMore={false}
        open={sectionOpen.mentionedEntities}
        onOpenChange={setOpen('mentionedEntities')}
        emptyMessage={t('rightPanel.emptyMentionedEntities')}
        noMatchMessage={t('rightPanel.noFilterMatches')}
      >
        <ul className="connection-list">
          {mentionedEntities.map((entity) => (
            <li
              key={`${entity.type}:${entity.id}`}
              className={`connection-item ${entity.type} clickable`}
              role="button"
              tabIndex={0}
              onClick={() => selectEntity(entity)}
              onKeyDown={(e) => handleEntityKeyDown(e, entity)}
            >
              <span className={`entity-type-badge ${entity.type}`} aria-hidden>
                {entity.type === 'person' ? <IconPerson /> : <IconOrganization />}
              </span>
              <ExpandableTruncatedText
                text={entity.label}
                lines={2}
                expandLabel={t('rightPanel.showFullName')}
                collapseLabel={t('rightPanel.hideFullName')}
              />
            </li>
          ))}
        </ul>
      </CollapsibleCard>}
    </aside>
  );
};

export default RightPanel;
