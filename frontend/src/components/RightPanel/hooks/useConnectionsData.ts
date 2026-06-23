// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  EntitySuggestion,
  EntityType,
  ConnectionsResponse,
  CollaboratorsPageResponse,
  MembersPageResponse,
  OrganizationsPageResponse,
  PublicationsPageResponse,
  NameSort,
  PublicationsSort,
  LoadError,
  SectionKey,
  SectionState,
  SectionCount,
  BoolSetter,
  CursorSetter,
} from "../../../types/types";
import {
  fetchCollaboratorsPage,
  fetchPublicationsPage,
  fetchOrganizationsPage,
  fetchMembersPage,
  fetchConnectionsCounts,
} from "../../../api";
import { DEFAULT_CONNECTIONS_SORTS, PAGE_SIZE } from "../constants";
import {
  buildOrganizationsPrefetchKey,
  buildPeoplePrefetchKey,
  buildPublicationsPrefetchKey,
} from "../prefetchKeys";
import {
  buildConnectionsSessionCacheKey,
  getConnectionsSessionCache,
  invalidateConnectionsSessionCacheForEntity,
  pruneExpiredConnectionsSessionCache,
  setConnectionsSessionCache,
} from "../connectionsSessionCache";
import {
  createInitialPagination,
  getEntityKey,
  getErrorMessage,
} from "../rightPanelUtils";
import { usePagePrefetch } from "./usePagePrefetch";

interface UseConnectionsDataArgs {
  selectedEntity: EntitySuggestion | null;
  peopleNameSort: NameSort;
  publicationsSort: PublicationsSort;
  organizationsNameSort: NameSort;
  publicationYearFrom: number | undefined;
  publicationYearTo: number | undefined;
  peopleNameFilter: string;
  publicationsTitleFilter: string;
  organizationsNameFilter: string;
}

/**
 * Owns the connections side-panel data lifecycle: initial bulk fetch, per-section
 * sort/filter refetch, and paginated load-more. Session TTL cache (~1h, LRU) restores
 * merged lists when revisiting the same entity with the same sort/filters/year (SPA
 * navigation, breadcrumbs, or browser history). Delegates next-page prefetch
 * (eager per-section slots) to `usePagePrefetch` and re-exposes its row refs
 * for callers to attach to their list footers.
 */
export function useConnectionsData({
  selectedEntity,
  peopleNameSort,
  publicationsSort,
  organizationsNameSort,
  publicationYearFrom,
  publicationYearTo,
  peopleNameFilter,
  publicationsTitleFilter,
  organizationsNameFilter,
}: UseConnectionsDataArgs) {
  const [connections, setConnections] = useState<ConnectionsResponse | null>(
    null,
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<LoadError | null>(null);
  const [pagination, setPagination] = useState<
    Record<SectionKey, SectionState>
  >(createInitialPagination);
  const [sectionCounts, setSectionCounts] = useState<{
    collaborators: SectionCount | null;
    publications: SectionCount | null;
    organizations: SectionCount | null;
    members: SectionCount | null;
  }>({
    collaborators: null,
    publications: null,
    organizations: null,
    members: null,
  });
  const [fetchNonce, setFetchNonce] = useState(0);

  // Independent cursors for the internal/external halves of the split sections.
  // Each group always loads PAGE_SIZE rows of its own kind, instead of slicing
  // one name-sorted page where the alphabet decides the internal/external mix.
  const [splitCursors, setSplitCursors] = useState<{
    collaborators: { internal: string | null; external: string | null };
    organizations: { internal: string | null; external: string | null };
  }>({
    collaborators: { internal: null, external: null },
    organizations: { internal: null, external: null },
  });

  /**
   * Per-section fetch sequence. Bumped on every new fetch start (initial load,
   * sort/year refetch, load-more). Each in-flight fetch captures the seq it
   * was started at and drops its response if a newer fetch has since started.
   * Prevents stale Load More responses from appending old-sort items to a
   * new-sort list.
   */
  const fetchSeqRef = useRef<Record<SectionKey, number>>({
    people: 0,
    publications: 0,
    organizations: 0,
  });
  const bumpFetchSeq = (section: SectionKey): number => {
    fetchSeqRef.current[section] += 1;
    return fetchSeqRef.current[section];
  };
  const isStaleFetch = (section: SectionKey, seq: number): boolean =>
    fetchSeqRef.current[section] !== seq;

  const prefetch = usePagePrefetch({
    selectedEntity,
    enabled: connections != null,
    pagination,
    peopleNameSort,
    publicationsSort,
    organizationsNameSort,
    publicationYearFrom,
    publicationYearTo,
    peopleNameFilter,
    publicationsTitleFilter,
    organizationsNameFilter,
  });

  /**
   * Latest sort/filter choices for the initial `/connections/entity` request (updated each render).
   * Used so retry (`fetchNonce`) respects current values without listing them in the effect deps.
   */
  const connectionSortsRef = useRef<{
    people: NameSort;
    publications: PublicationsSort;
    organizations: NameSort;
    peopleNameFilter: string;
    publicationsTitleFilter: string;
    organizationsNameFilter: string;
  }>({
    people: DEFAULT_CONNECTIONS_SORTS.people,
    publications: DEFAULT_CONNECTIONS_SORTS.publications,
    organizations: DEFAULT_CONNECTIONS_SORTS.organizations,
    peopleNameFilter: "",
    publicationsTitleFilter: "",
    organizationsNameFilter: "",
  });
  connectionSortsRef.current = {
    people: peopleNameSort,
    publications: publicationsSort,
    organizations: organizationsNameSort,
    peopleNameFilter,
    publicationsTitleFilter,
    organizationsNameFilter,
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
    peopleNameFilter: string;
    publicationsTitleFilter: string;
    organizationsNameFilter: string;
  }>({
    people: DEFAULT_CONNECTIONS_SORTS.people,
    publications: DEFAULT_CONNECTIONS_SORTS.publications,
    organizations: DEFAULT_CONNECTIONS_SORTS.organizations,
    peopleNameFilter: "",
    publicationsTitleFilter: "",
    organizationsNameFilter: "",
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

  const updateSection = (section: SectionKey, patch: Partial<SectionState>) => {
    setPagination((prev) => ({
      ...prev,
      [section]: { ...prev[section], ...patch },
    }));
  };

  useEffect(() => {
    publicationYearFiltersRef.current = {
      from: publicationYearFrom,
      to: publicationYearTo,
    };
  }, [publicationYearFrom, publicationYearTo]);

  useEffect(() => {
    if (!selectedEntity) {
      setConnections(null);
      setError(null);
      setPagination(createInitialPagination());
      setLoading(false);
      lastFetchedEntityKeyRef.current = null;
      prefetch.clearAll();
      return;
    }
    setConnections(null);
    prefetch.clearAll();
  }, [selectedEntity, prefetch]);

  useEffect(() => {
    if (!selectedEntity) return;

    prefetch.clearAll();
    const entityKey = getEntityKey(selectedEntity);
    const entityChangedForInitialLoad =
      lastFetchedEntityKeyRef.current !== entityKey;
    lastFetchedEntityKeyRef.current = entityKey;

    const yearFilters = entityChangedForInitialLoad
      ? { from: undefined as number | undefined, to: undefined as number | undefined }
      : {
          from: publicationYearFiltersRef.current.from,
          to: publicationYearFiltersRef.current.to,
        };

    const sorts = connectionSortsRef.current;
    const sessionCacheKey = buildConnectionsSessionCacheKey({
      entityKey,
      peopleNameSort: sorts.people,
      publicationsSort: sorts.publications,
      organizationsNameSort: sorts.organizations,
      peopleNameFilter: sorts.peopleNameFilter,
      publicationsTitleFilter: sorts.publicationsTitleFilter,
      organizationsNameFilter: sorts.organizationsNameFilter,
      publicationYearFrom: publicationYearFiltersRef.current.from,
      publicationYearTo: publicationYearFiltersRef.current.to,
    });

    let cancelled = false;
    setError(null);

    if (fetchNonce === 0) {
      const cached = getConnectionsSessionCache(sessionCacheKey);
      if (cached != null) {
        bumpFetchSeq("people");
        bumpFetchSeq("publications");
        bumpFetchSeq("organizations");
        setConnections(cached.connections);
        setPagination(cached.pagination);
        setSectionCounts(cached.sectionCounts);
        // Old snapshots (pre split-loading) lack cursors: reset so the groups
        // simply re-page from the server instead of showing a dead More button.
        setSplitCursors(
          cached.splitCursors ?? {
            collaborators: { internal: null, external: null },
            organizations: { internal: null, external: null },
          },
        );
        setLoading(false);
        return () => {
          cancelled = true;
        };
      }
    }

    // Seed an empty connections shell immediately so the panel chrome paints
    // at once and each section can fill in independently as its fetch resolves.
    // Without this the global `loading` flag would block the panel until the
    // slowest of the three section queries returned.
    const isOrganization = selectedEntity.type === "organization";
    setSplitCursors({
      collaborators: { internal: null, external: null },
      organizations: { internal: null, external: null },
    });
    setConnections({
      entity_id: selectedEntity.id,
      entity_type: selectedEntity.type as EntityType,
      collaborators: [],
      publications: [],
      organizations: [],
      members: [],
      collaborators_cursor: null,
      publications_cursor: null,
      organizations_cursor: null,
      members_cursor: null,
    });
    setPagination({
      people: { loading: true, hasMore: false, nextCursor: null },
      publications: { loading: true, hasMore: false, nextCursor: null },
      organizations: { loading: true, hasMore: false, nextCursor: null },
    });
    setSectionCounts({
      collaborators: null,
      publications: null,
      organizations: null,
      members: null,
    });
    setLoading(false);

    const peopleSeq = bumpFetchSeq("people");
    const publicationsSeq = bumpFetchSeq("publications");
    const organizationsSeq = bumpFetchSeq("organizations");

    const recordError = (err: unknown) => {
      if (cancelled) return;
      setError({ message: getErrorMessage(err) });
    };

    if (isOrganization) {
      fetchMembersPage(selectedEntity, PAGE_SIZE, null, sorts.people, sorts.peopleNameFilter || undefined)
        .then((data) => {
          if (cancelled || isStaleFetch("people", peopleSeq)) return;
          setConnections((prev) =>
            prev ? { ...prev, members: data.members } : prev,
          );
          setPagination((prev) => ({
            ...prev,
            people: {
              loading: false,
              hasMore: data.cursor != null,
              nextCursor: data.cursor,
            },
          }));
        })
        .catch(recordError);
    } else {
      // Split fetch: a full page of internal AND a full page of external
      // collaborators, paged independently afterwards.
      Promise.all([
        fetchCollaboratorsPage(selectedEntity, PAGE_SIZE, null, sorts.people, sorts.peopleNameFilter || undefined, true),
        fetchCollaboratorsPage(selectedEntity, PAGE_SIZE, null, sorts.people, sorts.peopleNameFilter || undefined, false),
      ])
        .then(([internalPage, externalPage]) => {
          if (cancelled || isStaleFetch("people", peopleSeq)) return;
          setConnections((prev) =>
            prev
              ? {
                  ...prev,
                  collaborators: [
                    ...internalPage.collaborators,
                    ...externalPage.collaborators,
                  ],
                }
              : prev,
          );
          setSplitCursors((prev) => ({
            ...prev,
            collaborators: {
              internal: internalPage.cursor,
              external: externalPage.cursor,
            },
          }));
          setPagination((prev) => ({
            ...prev,
            people: {
              loading: false,
              hasMore: internalPage.cursor != null || externalPage.cursor != null,
              nextCursor: null,
            },
          }));
        })
        .catch(recordError);
    }

    fetchPublicationsPage(
      selectedEntity,
      PAGE_SIZE,
      null,
      sorts.publications,
      yearFilters.from,
      yearFilters.to,
      sorts.publicationsTitleFilter || undefined,
    )
      .then((data) => {
        if (cancelled || isStaleFetch("publications", publicationsSeq)) return;
        setConnections((prev) =>
          prev ? { ...prev, publications: data.publications } : prev,
        );
        setPagination((prev) => ({
          ...prev,
          publications: {
            loading: false,
            hasMore: data.cursor != null,
            nextCursor: data.cursor,
          },
        }));
      })
      .catch(recordError);

    Promise.all([
      fetchOrganizationsPage(selectedEntity, PAGE_SIZE, null, sorts.organizations, sorts.organizationsNameFilter || undefined, true),
      fetchOrganizationsPage(selectedEntity, PAGE_SIZE, null, sorts.organizations, sorts.organizationsNameFilter || undefined, false),
    ])
      .then(([internalPage, externalPage]) => {
        if (cancelled || isStaleFetch("organizations", organizationsSeq))
          return;
        setConnections((prev) =>
          prev
            ? {
                ...prev,
                organizations: [
                  ...internalPage.organizations,
                  ...externalPage.organizations,
                ],
              }
            : prev,
        );
        setSplitCursors((prev) => ({
          ...prev,
          organizations: {
            internal: internalPage.cursor,
            external: externalPage.cursor,
          },
        }));
        setPagination((prev) => ({
          ...prev,
          organizations: {
            loading: false,
            hasMore: internalPage.cursor != null || externalPage.cursor != null,
            nextCursor: null,
          },
        }));
      })
      .catch(recordError);

    // Authoritative section sizes — runs in parallel, usually finishes well
    // before the page queries since the cypher caps at LIMIT 501. Failure
    // here is non-fatal: the badge falls back to the loaded `{n}+` lower-bound.
    fetchConnectionsCounts(selectedEntity, yearFilters.from, yearFilters.to, {
      peopleNameFilter: sorts.peopleNameFilter,
      publicationsTitleFilter: sorts.publicationsTitleFilter,
      organizationsNameFilter: sorts.organizationsNameFilter,
    })
      .then((counts) => {
        if (cancelled) return;
        setSectionCounts({
          collaborators: counts.collaborators,
          publications: counts.publications,
          organizations: counts.organizations,
          members: counts.members,
        });
      })
      .catch(() => {
        /* counts are decorative; silent fall-back to paginated lower-bound */
      });

    return () => {
      cancelled = true;
    };
  }, [selectedEntity, fetchNonce, prefetch.clearAll]);

  /**
   * Apply `updater` to the connections state only when the currently loaded
   * entity matches `requestKey`. Discards the update silently when the user
   * has navigated away mid-fetch so stale responses never overwrite a newer
   * entity's data.
   */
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

  /**
   * Clear a section's current data and re-fetch its first page using the
   * active sort/filter settings. Also invalidates any prefetch slot for that
   * section and bumps the internal sequence counter so any in-flight Load More
   * request for this section discards its response.
   */
  const refetchSection = useCallback(
    async (sectionKey: SectionKey): Promise<void> => {
      if (!selectedEntity) return;
      prefetch.invalidate(sectionKey);
      const requestEntityKey = getEntityKey(selectedEntity);
      const seq = bumpFetchSeq(sectionKey);
      setConnections((prev) => {
        if (
          !prev ||
          getEntityKey({ id: prev.entity_id, type: prev.entity_type }) !==
            requestEntityKey
        ) {
          return prev;
        }
        switch (sectionKey) {
          case "people":
            return selectedEntity.type === "organization"
              ? { ...prev, members: [], members_cursor: null }
              : { ...prev, collaborators: [], collaborators_cursor: null };
          case "publications":
            return { ...prev, publications: [], publications_cursor: null };
          case "organizations":
            return { ...prev, organizations: [], organizations_cursor: null };
          default:
            return prev;
        }
      });
      updateSection(sectionKey, {
        loading: true,
        hasMore: false,
        nextCursor: null,
      });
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
                peopleNameFilter || undefined,
              );
              if (isStaleFetch("people", seq)) return;
              mergeIfCurrent(requestEntityKey, (prev) => ({
                ...prev,
                members: page.members,
              }));
              updateSection("people", {
                hasMore: page.cursor != null,
                nextCursor: page.cursor,
              });
            } else {
              // Split fetch (same as the initial load): a full page of internal
              // AND external collaborators with independent cursors, so the
              // per-group Load More survives sort/filter changes.
              const [internalPage, externalPage] = await Promise.all([
                fetchCollaboratorsPage(selectedEntity, PAGE_SIZE, null, peopleNameSort, peopleNameFilter || undefined, true),
                fetchCollaboratorsPage(selectedEntity, PAGE_SIZE, null, peopleNameSort, peopleNameFilter || undefined, false),
              ]);
              if (isStaleFetch("people", seq)) return;
              mergeIfCurrent(requestEntityKey, (prev) => ({
                ...prev,
                collaborators: [
                  ...internalPage.collaborators,
                  ...externalPage.collaborators,
                ],
              }));
              setSplitCursors((prev) => ({
                ...prev,
                collaborators: {
                  internal: internalPage.cursor,
                  external: externalPage.cursor,
                },
              }));
              updateSection("people", {
                hasMore: internalPage.cursor != null || externalPage.cursor != null,
                nextCursor: null,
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
              publicationsTitleFilter || undefined,
            );
            if (isStaleFetch("publications", seq)) return;
            mergeIfCurrent(requestEntityKey, (prev) => ({
              ...prev,
              publications: page.publications,
            }));
            updateSection("publications", {
              hasMore: page.cursor != null,
              nextCursor: page.cursor,
            });
            // Year filter change → publications count is stale. Refire counts
            // so the badge reflects the filtered total. Other section counts
            // don't depend on year so the call is partly redundant, but the
            // response is a single round-trip and the cypher caps cheaply.
            fetchConnectionsCounts(
              selectedEntity,
              publicationYearFrom,
              publicationYearTo,
              {
                peopleNameFilter,
                publicationsTitleFilter,
                organizationsNameFilter,
              },
            )
              .then((counts) => {
                setSectionCounts({
                  collaborators: counts.collaborators,
                  publications: counts.publications,
                  organizations: counts.organizations,
                  members: counts.members,
                });
              })
              .catch(() => {
                /* counts decorative; silent fall-back */
              });
            return;
          }
          case "organizations": {
            const [internalPage, externalPage] = await Promise.all([
              fetchOrganizationsPage(selectedEntity, PAGE_SIZE, null, organizationsNameSort, organizationsNameFilter || undefined, true),
              fetchOrganizationsPage(selectedEntity, PAGE_SIZE, null, organizationsNameSort, organizationsNameFilter || undefined, false),
            ]);
            if (isStaleFetch("organizations", seq)) return;
            mergeIfCurrent(requestEntityKey, (prev) => ({
              ...prev,
              organizations: [
                ...internalPage.organizations,
                ...externalPage.organizations,
              ],
            }));
            setSplitCursors((prev) => ({
              ...prev,
              organizations: {
                internal: internalPage.cursor,
                external: externalPage.cursor,
              },
            }));
            updateSection("organizations", {
              hasMore: internalPage.cursor != null || externalPage.cursor != null,
              nextCursor: null,
            });
            return;
          }
          default:
            return;
        }
      } catch (err: unknown) {
        if (isStaleFetch(sectionKey, seq)) return;
        setError({ message: getErrorMessage(err) });
      } finally {
        if (!isStaleFetch(sectionKey, seq)) {
          updateSection(sectionKey, { loading: false });
        }
      }
    },
    [
      selectedEntity,
      peopleNameSort,
      publicationsSort,
      organizationsNameSort,
      publicationYearFrom,
      publicationYearTo,
      peopleNameFilter,
      publicationsTitleFilter,
      organizationsNameFilter,
      mergeIfCurrent,
      prefetch,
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
        peopleNameFilter,
        publicationsTitleFilter,
        organizationsNameFilter,
      };
      lastPublicationYearRef.current = {
        from: publicationYearFrom,
        to: publicationYearTo,
      };
      return;
    }

    if (
      lastSortRef.current.people !== peopleNameSort ||
      lastSortRef.current.peopleNameFilter !== peopleNameFilter
    ) {
      void refetchSection("people");
      fetchConnectionsCounts(selectedEntity, publicationYearFrom, publicationYearTo, {
        peopleNameFilter,
        publicationsTitleFilter,
        organizationsNameFilter,
      })
        .then((counts) => {
          setSectionCounts({
            collaborators: counts.collaborators,
            publications: counts.publications,
            organizations: counts.organizations,
            members: counts.members,
          });
        })
        .catch(() => {
          /* counts decorative; silent fall-back */
        });
    }
    const publicationsOrYearChanged =
      lastSortRef.current.publications !== publicationsSort ||
      lastSortRef.current.publicationsTitleFilter !== publicationsTitleFilter ||
      lastPublicationYearRef.current.from !== publicationYearFrom ||
      lastPublicationYearRef.current.to !== publicationYearTo;
    if (publicationsOrYearChanged) {
      void refetchSection("publications");
    }
    if (
      lastSortRef.current.organizations !== organizationsNameSort ||
      lastSortRef.current.organizationsNameFilter !== organizationsNameFilter
    ) {
      void refetchSection("organizations");
      fetchConnectionsCounts(selectedEntity, publicationYearFrom, publicationYearTo, {
        peopleNameFilter,
        publicationsTitleFilter,
        organizationsNameFilter,
      })
        .then((counts) => {
          setSectionCounts({
            collaborators: counts.collaborators,
            publications: counts.publications,
            organizations: counts.organizations,
            members: counts.members,
          });
        })
        .catch(() => {
          /* counts decorative; silent fall-back */
        });
    }
    lastSortRef.current = {
      people: peopleNameSort,
      publications: publicationsSort,
      organizations: organizationsNameSort,
      peopleNameFilter,
      publicationsTitleFilter,
      organizationsNameFilter,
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
    peopleNameFilter,
    publicationsTitleFilter,
    organizationsNameFilter,
    refetchSection,
  ]);

  const retry = useCallback(() => {
    if (selectedEntity) {
      invalidateConnectionsSessionCacheForEntity(
        getEntityKey(selectedEntity),
      );
    }
    setFetchNonce((n) => n + 1);
  }, [selectedEntity]);

  useEffect(() => {
    if (!selectedEntity || !connections) return;
    if (
      getEntityKey({
        id: connections.entity_id,
        type: connections.entity_type,
      }) !== getEntityKey(selectedEntity)
    ) {
      return;
    }
    if (
      pagination.people.loading ||
      pagination.publications.loading ||
      pagination.organizations.loading
    ) {
      return;
    }

    pruneExpiredConnectionsSessionCache();

    const key = buildConnectionsSessionCacheKey({
      entityKey: getEntityKey(selectedEntity),
      peopleNameSort,
      publicationsSort,
      organizationsNameSort,
      peopleNameFilter,
      publicationsTitleFilter,
      organizationsNameFilter,
      publicationYearFrom,
      publicationYearTo,
    });

    setConnectionsSessionCache(key, {
      connections,
      pagination,
      sectionCounts,
      splitCursors,
    });
  }, [
    selectedEntity,
    connections,
    pagination,
    sectionCounts,
    splitCursors,
    peopleNameSort,
    publicationsSort,
    organizationsNameSort,
    publicationYearFrom,
    publicationYearTo,
    peopleNameFilter,
    publicationsTitleFilter,
    organizationsNameFilter,
  ]);

  const peopleItems = useMemo(() => {
    if (!connections) return [];
    return connections.entity_type === "organization"
      ? connections.members
      : connections.collaborators;
  }, [connections]);

  /**
   * Generic "load next page" helper shared by all three paginated sections.
   *
   * Attempts to consume a prefetched page first; falls back to `args.fetchPage`
   * when no prefetch is ready. A sequence number captured before the await
   * ensures that a sort/filter change mid-fetch causes the response to be
   * dropped rather than appended to the wrong list.
   */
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
    // Capture seq BEFORE the await so a sort/filter change that fires mid-fetch
    // bumps the seq and causes this Load More's response to be dropped — otherwise
    // the appended page would mix old-sort items into a new-sort list.
    const seq = bumpFetchSeq(args.sectionKey);
    args.setLoading(true);
    setError(null);
    try {
      const page = await prefetch.consumePrefetch(
        args.sectionKey,
        args.prefetchKey,
        () => args.fetchPage(selectedEntity, args.cursor),
      );
      if (isStaleFetch(args.sectionKey, seq)) return;
      mergeIfCurrent(requestEntityKey, (prev) => args.merge(prev, page));
      args.setHasMore(page.cursor != null);
      args.setCursor(page.cursor);
    } catch (err: unknown) {
      if (isStaleFetch(args.sectionKey, seq)) return;
      setError({ message: getErrorMessage(err) });
    } finally {
      if (!isStaleFetch(args.sectionKey, seq)) {
        args.setLoading(false);
      }
    }
  };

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
                    peopleNameFilter,
                  )
                : "",
            fetchPage: (entity, c) =>
              fetchMembersPage(entity, PAGE_SIZE, c, peopleNameSort, peopleNameFilter || undefined),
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
                    peopleNameFilter,
                  )
                : "",
            fetchPage: (entity, c) =>
              fetchCollaboratorsPage(entity, PAGE_SIZE, c, peopleNameSort, peopleNameFilter || undefined),
            merge: (prev, page) => ({
              ...prev,
              collaborators: [...prev.collaborators, ...page.collaborators],
            }),
          });
        }
        return;
      case "publications":
        await loadMoreConnections<PublicationsPageResponse>({
          ...commonArgs,
          prefetchKey:
            cursor != null
              ? buildPublicationsPrefetchKey(
                  entityKey,
                  cursor,
                  publicationsSort,
                  publicationYearFrom,
                  publicationYearTo,
                  publicationsTitleFilter,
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
              publicationsTitleFilter || undefined,
            ),
          merge: (prev, page) => ({
            ...prev,
            publications: [...prev.publications, ...page.publications],
          }),
        });
        return;
      case "organizations":
        await loadMoreConnections<OrganizationsPageResponse>({
          ...commonArgs,
          prefetchKey:
            cursor != null
              ? buildOrganizationsPrefetchKey(
                  entityKey,
                  cursor,
                  organizationsNameSort,
                  organizationsNameFilter,
                )
              : "",
          fetchPage: (entity, c) =>
            fetchOrganizationsPage(entity, PAGE_SIZE, c, organizationsNameSort, organizationsNameFilter || undefined),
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

  // Load the next page for one half of a split section (internal or external).
  // Members/publications keep the legacy combined pagination.
  const onLoadMoreGroup = async (
    section: "collaborators" | "organizations",
    group: "internal" | "external",
  ): Promise<void> => {
    if (!selectedEntity || !connections) return;
    const cursor = splitCursors[section][group];
    if (cursor == null) return;
    const sectionKey: SectionKey = section === "collaborators" ? "people" : "organizations";
    const seq = bumpFetchSeq(sectionKey);
    setPagination((prev) => ({
      ...prev,
      [sectionKey]: { ...prev[sectionKey], loading: true },
    }));
    try {
      if (section === "collaborators") {
        const page = await fetchCollaboratorsPage(
          selectedEntity,
          PAGE_SIZE,
          cursor,
          peopleNameSort,
          peopleNameFilter || undefined,
          group === "internal",
        );
        if (isStaleFetch(sectionKey, seq)) return;
        setConnections((prev) =>
          prev
            ? { ...prev, collaborators: [...prev.collaborators, ...page.collaborators] }
            : prev,
        );
        setSplitCursors((prev) => ({
          ...prev,
          collaborators: { ...prev.collaborators, [group]: page.cursor },
        }));
      } else {
        const page = await fetchOrganizationsPage(
          selectedEntity,
          PAGE_SIZE,
          cursor,
          organizationsNameSort,
          organizationsNameFilter || undefined,
          group === "internal",
        );
        if (isStaleFetch(sectionKey, seq)) return;
        setConnections((prev) =>
          prev
            ? { ...prev, organizations: [...prev.organizations, ...page.organizations] }
            : prev,
        );
        setSplitCursors((prev) => ({
          ...prev,
          organizations: { ...prev.organizations, [group]: page.cursor },
        }));
      }
    } catch (err) {
      setError({ message: getErrorMessage(err) });
    } finally {
      setPagination((prev) => ({
        ...prev,
        [sectionKey]: { ...prev[sectionKey], loading: false },
      }));
    }
  };

  const onLoadMorePeople = (): Promise<void> => onLoadMore("people");
  const onLoadMorePublications = (): Promise<void> =>
    onLoadMore("publications");
  const onLoadMoreOrganizations = (): Promise<void> =>
    onLoadMore("organizations");

  return {
    connections,
    loading,
    error,
    pagination,
    sectionCounts,
    splitCursors,
    onLoadMoreGroup,
    peopleItems,
    onLoadMorePeople,
    onLoadMorePublications,
    onLoadMoreOrganizations,
    retry,
    loadMorePeopleRowRef: prefetch.loadMorePeopleRowRef,
    loadMorePublicationsRowRef: prefetch.loadMorePublicationsRowRef,
    loadMoreOrganizationsRowRef: prefetch.loadMoreOrganizationsRowRef,
  };
}
