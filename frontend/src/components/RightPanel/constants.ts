// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { NameSort, PublicationsSort } from "../../types/types";

export const PAGE_SIZE = 10;

/** Delay before applied year bounds trigger API refetch (ms). */
export const PUBLICATION_YEAR_FILTER_DEBOUNCE_MS = 400;

/** Delay before a name/title search triggers an API refetch (ms). */
export const SEARCH_FILTER_DEBOUNCE_MS = 300;

/** One hour — matches product expectation for “recent” revisits (breadcrumb / history). */
export const CONNECTIONS_SESSION_CACHE_TTL_MS = 60 * 60 * 1000;

/** Max distinct cache keys kept in memory (LRU beyond TTL). */
export const CONNECTIONS_SESSION_CACHE_MAX_ENTRIES = 16;

/** Must stay aligned with the reset state when `selectedEntity` changes. */
export const DEFAULT_CONNECTIONS_SORTS = {
  people: "name_asc",
  publications: "year_desc",
  organizations: "name_asc",
} as const satisfies {
  people: NameSort;
  publications: PublicationsSort;
  organizations: NameSort;
};

export const defaultSectionOpen = {
  people: false,
  externalCollaborators: false,
  publications: false,
  organizations: false,
};
