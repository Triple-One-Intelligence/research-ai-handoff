// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useCallback, useEffect, useMemo, useRef } from "react";
import type {
  EntitySuggestion,
  NameSort,
  PublicationsSort,
  SectionKey,
  SectionState,
} from "../../../types/types";
import {
  fetchCollaboratorsPage,
  fetchMembersPage,
  fetchOrganizationsPage,
  fetchPublicationsPage,
} from "../../../api";
import { PAGE_SIZE } from "../constants";
import {
  buildOrganizationsPrefetchKey,
  buildPeoplePrefetchKey,
  buildPublicationsPrefetchKey,
} from "../prefetchKeys";
import { emptyPrefetchSlots, getEntityKey } from "../rightPanelUtils";

interface UsePagePrefetchArgs {
  selectedEntity: EntitySuggestion | null;
  /** Gate prefetching until the initial bulk load has resolved. */
  enabled: boolean;
  pagination: Record<SectionKey, SectionState>;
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
 * Owns next-page prefetch slots for connections lists.
 *
 * Whenever a section has a next cursor and is not loading, the hook starts a fetch
 * for the following page and stashes the in-flight promise keyed by entity + sort
 * + cursor (+ year bounds for publications). Load-more then calls `consumePrefetch`
 * to take the cached promise if its key still matches the current request, or fall
 * back to a fresh fetch otherwise.
 *
 * Stale slots (after sort/year change or entity switch) are cleared via
 * `invalidate` / `clearAll`.
 */
export function usePagePrefetch({
  selectedEntity,
  enabled,
  pagination,
  peopleNameSort,
  publicationsSort,
  organizationsNameSort,
  publicationYearFrom,
  publicationYearTo,
  peopleNameFilter,
  publicationsTitleFilter,
  organizationsNameFilter,
}: UsePagePrefetchArgs) {
  const slotsRef = useRef(emptyPrefetchSlots());
  const loadMorePeopleRowRef = useRef<HTMLDivElement | null>(null);
  const loadMorePublicationsRowRef = useRef<HTMLDivElement | null>(null);
  const loadMoreOrganizationsRowRef = useRef<HTMLDivElement | null>(null);

  const startNextPagePrefetch = useCallback(
    (sectionKey: SectionKey) => {
      if (!selectedEntity || !enabled) return;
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
            peopleNameFilter,
          );
          if (slotsRef.current.people?.key === key) return;
          const promise = isOrg
            ? fetchMembersPage(
                selectedEntity,
                PAGE_SIZE,
                cursor,
                peopleNameSort,
                peopleNameFilter || undefined,
              )
            : fetchCollaboratorsPage(
                selectedEntity,
                PAGE_SIZE,
                cursor,
                peopleNameSort,
                peopleNameFilter || undefined,
              );
          slotsRef.current.people = { key, promise };
          promise.catch(() => {
            if (slotsRef.current.people?.key === key) {
              slotsRef.current.people = null;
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
            publicationsTitleFilter,
          );
          if (slotsRef.current.publications?.key === key) return;
          const promise = fetchPublicationsPage(
            selectedEntity,
            PAGE_SIZE,
            cursor,
            publicationsSort,
            publicationYearFrom,
            publicationYearTo,
            publicationsTitleFilter || undefined,
          );
          slotsRef.current.publications = { key, promise };
          promise.catch(() => {
            if (slotsRef.current.publications?.key === key) {
              slotsRef.current.publications = null;
            }
          });
          return;
        }
        case "organizations": {
          const key = buildOrganizationsPrefetchKey(
            entityKey,
            cursor,
            organizationsNameSort,
            organizationsNameFilter,
          );
          if (slotsRef.current.organizations?.key === key) return;
          const promise = fetchOrganizationsPage(
            selectedEntity,
            PAGE_SIZE,
            cursor,
            organizationsNameSort,
            organizationsNameFilter || undefined,
          );
          slotsRef.current.organizations = { key, promise };
          promise.catch(() => {
            if (slotsRef.current.organizations?.key === key) {
              slotsRef.current.organizations = null;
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
      enabled,
      pagination,
      peopleNameSort,
      publicationsSort,
      organizationsNameSort,
      publicationYearFrom,
      publicationYearTo,
      peopleNameFilter,
      publicationsTitleFilter,
      organizationsNameFilter,
    ],
  );

  useEffect(() => {
    if (!enabled || !selectedEntity) return;
    const sections: SectionKey[] = [
      "people",
      "publications",
      "organizations",
    ];
    for (const sectionKey of sections) {
      const section = pagination[sectionKey];
      if (
        section.hasMore &&
        section.nextCursor != null &&
        !section.loading
      ) {
        startNextPagePrefetch(sectionKey);
      }
    }
  }, [enabled, selectedEntity, pagination, startNextPagePrefetch]);

  /**
   * Returns the prefetched promise for `sectionKey` if its key still matches
   * `prefetchKey`, otherwise calls `fallback`. The slot is cleared once consumed.
   */
  const consumePrefetch = useCallback(
    async <TPage>(
      sectionKey: SectionKey,
      prefetchKey: string,
      fallback: () => Promise<TPage>,
    ): Promise<TPage> => {
      const slot = slotsRef.current[sectionKey];
      if (slot != null && slot.key === prefetchKey) {
        const page = (await slot.promise) as unknown as TPage;
        if (slotsRef.current[sectionKey]?.key === prefetchKey) {
          slotsRef.current[sectionKey] = null;
        }
        return page;
      }
      return fallback();
    },
    [],
  );

  const invalidate = useCallback((sectionKey: SectionKey) => {
    slotsRef.current[sectionKey] = null;
  }, []);

  const clearAll = useCallback(() => {
    slotsRef.current = emptyPrefetchSlots();
  }, []);

  // Stabilize the returned object so consumers can include it in effect/callback
  // deps without triggering re-runs each render. Refs are already stable; the
  // methods are useCallback with empty deps.
  return useMemo(
    () => ({
      loadMorePeopleRowRef,
      loadMorePublicationsRowRef,
      loadMoreOrganizationsRowRef,
      consumePrefetch,
      invalidate,
      clearAll,
    }),
    [consumePrefetch, invalidate, clearAll],
  );
}
