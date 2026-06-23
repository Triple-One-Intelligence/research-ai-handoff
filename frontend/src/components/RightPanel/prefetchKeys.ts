// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { NameSort, PublicationsSort } from "../../types/types";

/**
 * Creates a cache key for collaborator/member prefetch requests.
 *
 * Includes entity identity, list kind, cursor, and active sort so stale prefetch
 * results are never reused after sort/entity changes.
 */
export function buildPeoplePrefetchKey(
  entityKey: string,
  listKind: "members" | "collaborators",
  cursor: string,
  sort: NameSort,
  nameFilter: string,
): string {
  return `${entityKey}|people|${listKind}|${cursor}|${sort}|${nameFilter}`;
}

/**
 * Creates a cache key for publications prefetch requests.
 *
 * Year bounds and title filter are part of the key because they change result contents.
 */
export function buildPublicationsPrefetchKey(
  entityKey: string,
  cursor: string,
  sort: PublicationsSort,
  yearFrom: number | undefined,
  yearTo: number | undefined,
  titleFilter: string,
): string {
  return `${entityKey}|publications|${cursor}|${sort}|${yearFrom ?? ""}|${yearTo ?? ""}|${titleFilter}`;
}

/**
 * Creates a cache key for organization prefetch requests.
 */
export function buildOrganizationsPrefetchKey(
  entityKey: string,
  cursor: string,
  sort: NameSort,
  nameFilter: string,
): string {
  return `${entityKey}|organizations|${cursor}|${sort}|${nameFilter}`;
}
