// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type {
  ConnectionsResponse,
  NameSort,
  PublicationsSort,
  SectionKey,
  SectionState,
  SectionCount,
} from "../../types/types";
import {
  CONNECTIONS_SESSION_CACHE_MAX_ENTRIES,
  CONNECTIONS_SESSION_CACHE_TTL_MS,
} from "./constants";

export type ConnectionsSessionSectionCounts = {
  collaborators: SectionCount | null;
  publications: SectionCount | null;
  organizations: SectionCount | null;
  members: SectionCount | null;
};

export type ConnectionsSplitCursors = {
  collaborators: { internal: string | null; external: string | null };
  organizations: { internal: string | null; external: string | null };
};

export type ConnectionsSessionSnapshot = {
  connections: ConnectionsResponse;
  pagination: Record<SectionKey, SectionState>;
  sectionCounts: ConnectionsSessionSectionCounts;
  /** Per-group cursors for the split (internal/external) sections; absent in
   *  snapshots saved before the split-loading change. */
  splitCursors?: ConnectionsSplitCursors;
  savedAt: number;
};

type CacheEntry = {
  snapshot: ConnectionsSessionSnapshot;
};

const store = new Map<string, CacheEntry>();

/**
 * Move `key` to the end of the insertion-order map so it becomes the most
 * recently used entry. The Map iteration order doubles as the LRU queue.
 */
function touchKey(key: string, entry: CacheEntry) {
  store.delete(key);
  store.set(key, entry);
}

/**
 * Evict the least-recently-used entries until the store is within
 * `CONNECTIONS_SESSION_CACHE_MAX_ENTRIES`. Relies on Map insertion order —
 * the first key is always the oldest (least recently touched).
 */
function evictLruIfNeeded() {
  while (store.size > CONNECTIONS_SESSION_CACHE_MAX_ENTRIES) {
    const oldest = store.keys().next().value as string | undefined;
    if (oldest === undefined) break;
    store.delete(oldest);
  }
}

export function buildConnectionsSessionCacheKey(args: {
  entityKey: string;
  peopleNameSort: NameSort;
  publicationsSort: PublicationsSort;
  organizationsNameSort: NameSort;
  peopleNameFilter: string;
  publicationsTitleFilter: string;
  organizationsNameFilter: string;
  publicationYearFrom: number | undefined;
  publicationYearTo: number | undefined;
}): string {
  const yf = args.publicationYearFrom ?? "";
  const yt = args.publicationYearTo ?? "";
  return [
    args.entityKey,
    args.peopleNameSort,
    args.publicationsSort,
    args.organizationsNameSort,
    args.peopleNameFilter,
    args.publicationsTitleFilter,
    args.organizationsNameFilter,
    yf,
    yt,
  ].join("|");
}

/**
 * Produce a shallow-enough clone of `snapshot` so React state updates in the
 * hook cannot mutate data that is still held in the cache. Each top-level list
 * (collaborators, publications, etc.) is spread into a new array; nested
 * objects within items are not deep-cloned.
 */
function cloneSnapshot(snapshot: ConnectionsSessionSnapshot): ConnectionsSessionSnapshot {
  const { connections, pagination, sectionCounts, savedAt } = snapshot;
  return {
    savedAt,
    connections: {
      ...connections,
      collaborators: [...connections.collaborators],
      publications: [...connections.publications],
      organizations: [...connections.organizations],
      members: [...connections.members],
    },
    pagination: {
      people: { ...pagination.people },
      publications: { ...pagination.publications },
      organizations: { ...pagination.organizations },
    },
    sectionCounts: {
      collaborators: sectionCounts.collaborators,
      publications: sectionCounts.publications,
      organizations: sectionCounts.organizations,
      members: sectionCounts.members,
    },
  };
}

/**
 * Returns a fresh snapshot if the key exists and is younger than TTL, otherwise null.
 * Updates LRU order on hit.
 */
export function getConnectionsSessionCache(
  key: string,
  now: number = Date.now(),
): ConnectionsSessionSnapshot | null {
  const entry = store.get(key);
  if (!entry) return null;
  if (now - entry.snapshot.savedAt > CONNECTIONS_SESSION_CACHE_TTL_MS) {
    store.delete(key);
    return null;
  }
  touchKey(key, entry);
  return cloneSnapshot(entry.snapshot);
}

/**
 * Persists a deep-ish copy so later React updates cannot mutate cached data.
 */
export function setConnectionsSessionCache(
  key: string,
  snapshot: Omit<ConnectionsSessionSnapshot, "savedAt"> & { savedAt?: number },
): void {
  const savedAt = snapshot.savedAt ?? Date.now();
  const full: ConnectionsSessionSnapshot = {
    ...snapshot,
    savedAt,
    connections: {
      ...snapshot.connections,
      collaborators: [...snapshot.connections.collaborators],
      publications: [...snapshot.connections.publications],
      organizations: [...snapshot.connections.organizations],
      members: [...snapshot.connections.members],
    },
    pagination: {
      people: { ...snapshot.pagination.people },
      publications: { ...snapshot.pagination.publications },
      organizations: { ...snapshot.pagination.organizations },
    },
    sectionCounts: { ...snapshot.sectionCounts },
  };
  if (store.has(key)) {
    store.delete(key);
  }
  store.set(key, { snapshot: full });
  evictLruIfNeeded();
}

/** Drop any cached snapshots for this entity (all sort/filter variants). */
export function invalidateConnectionsSessionCacheForEntity(entityKey: string): void {
  const prefix = `${entityKey}|`;
  for (const k of [...store.keys()]) {
    if (k.startsWith(prefix)) {
      store.delete(k);
    }
  }
}

/** Removes expired entries (lazy cleanup); optional call from get/set paths. */
export function pruneExpiredConnectionsSessionCache(now: number = Date.now()): void {
  for (const [k, entry] of [...store.entries()]) {
    if (now - entry.snapshot.savedAt > CONNECTIONS_SESSION_CACHE_TTL_MS) {
      store.delete(k);
    }
  }
}
