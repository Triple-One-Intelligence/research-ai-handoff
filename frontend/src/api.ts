// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import axios from "axios";
import type {
  AutocompleteApiSuggestion,
  EntitySuggestion,
  EntityRef,
  ConnectionsResponse,
  HighlightsResponse,
  CollaboratorsPageResponse,
  PublicationsPageResponse,
  OrganizationsPageResponse,
  MembersPageResponse,
  NameSort,
  PublicationsSort,
  EntityType,
} from "./types/types";
import { showErrorToast } from "./toast";

// Single source of truth for the API base URL
export const API_BASE = import.meta.env.VITE_API_URL || "/api";

// Pattern: Singleton — single shared axios instance for all API calls
const api = axios.create({
  baseURL: API_BASE,
});

// Global error interceptor: shows a toast for every failed API call.
// The error is re-thrown so local handlers (e.g. RightPanel retry) still work.
api.interceptors.response.use(
  (response) => response,
  (error) => {
    showErrorToast(error);
    return Promise.reject(error);
  },
);

// Adapter for backend autocomplete schema:
// The backend returns `suggestions[]` items as `{ id, type, name }`,
// which we normalize into frontend `EntitySuggestion` as `{ id, type, label }`.
interface SuggestionsResponse {
  suggestions: AutocompleteApiSuggestion[];
}

/**
 * Fetches autocomplete suggestions and normalizes backend identifiers to frontend shape.
 *
 * @throws AxiosError If the autocomplete request fails or returns a non-2xx response.
 */
export const searchEntities = async (
  query: string,
  limit: number = 10,
): Promise<EntitySuggestion[]> => {
  const params = new URLSearchParams();
  params.append("query", query);
  // Backend expects `limit` as a query string.
  params.append("limit", limit.toString());

  const response = await api.get<SuggestionsResponse>(
    `/autocomplete?${params.toString()}`,
  );

  return (response.data.suggestions ?? []).map((suggestion) => ({
    id: suggestion.id,
    type: suggestion.type,
    label: suggestion.name,
  }));
};

/**
 * Loads the initial combined connections payload for an entity page.
 *
 * @throws AxiosError If the backend rejects the request (validation/server/connectivity).
 */
export const fetchConnections = async (
  entity: EntityRef,
  pageSize?: number,
  sorts?: {
    sortCollaborators?: NameSort;
    sortPublications?: PublicationsSort;
    sortOrganizations?: NameSort;
    sortMembers?: NameSort;
  },
  filters?: {
    publicationYearFrom?: number;
    publicationYearTo?: number;
  },
): Promise<ConnectionsResponse> => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  params.append("entity_type", entity.type);

  if (pageSize != null) {
    // Request only a single page worth of each list for the initial entity load.
    params.append("max_publications", pageSize.toString());
    params.append("max_collaborators", pageSize.toString());
    params.append("max_organizations", pageSize.toString());
    params.append("max_members", pageSize.toString());
  }
  if (sorts?.sortCollaborators)
    params.append("sort_collaborators", sorts.sortCollaborators);
  if (sorts?.sortPublications)
    params.append("sort_publications", sorts.sortPublications);
  if (sorts?.sortOrganizations)
    params.append("sort_organizations", sorts.sortOrganizations);
  if (sorts?.sortMembers) params.append("sort_members", sorts.sortMembers);
  if (filters?.publicationYearFrom != null) {
    params.append("publication_year_from", String(filters.publicationYearFrom));
  }
  if (filters?.publicationYearTo != null) {
    params.append("publication_year_to", String(filters.publicationYearTo));
  }

  const response = await api.get<ConnectionsResponse>(
    `/connections/entity?${params.toString()}`,
  );
  return response.data;
};

export type NameSortPageOptions = { cursor?: string | null; sort?: NameSort };

/** Only `/connections/publications` accepts publication year bounds. */
export type PublicationsPageOptions = {
  cursor?: string | null;
  sort?: PublicationsSort;
  publicationYearFrom?: number;
  publicationYearTo?: number;
};

/**
 * Loads one collaborators page using cursor-based pagination.
 *
 * @throws AxiosError If the request fails.
 */
export const fetchCollaboratorsPage = async (
  entity: EntityRef,
  limit: number,
  cursor?: string | null,
  sort?: NameSort,
): Promise<CollaboratorsPageResponse> => {
  const response = await fetchConnectionsPage<CollaboratorsPageResponse>(
    "/connections/collaborators",
    entity,
    limit,
    { cursor, sort },
  );
  return response.data;
};

/**
 * Loads one publications page, optionally constrained by publication year bounds.
 *
 * @throws AxiosError If the request fails.
 */
export const fetchPublicationsPage = async (
  entity: EntityRef,
  limit: number,
  cursor?: string | null,
  sort?: PublicationsSort,
  publicationYearFrom?: number,
  publicationYearTo?: number,
): Promise<PublicationsPageResponse> => {
  const response = await fetchConnectionsPage<PublicationsPageResponse>(
    "/connections/publications",
    entity,
    limit,
    { cursor, sort, publicationYearFrom, publicationYearTo },
  );
  return response.data;
};

/**
 * Loads one organizations page for the selected entity.
 *
 * @throws AxiosError If the request fails.
 */
export const fetchOrganizationsPage = async (
  entity: EntityRef,
  limit: number,
  cursor?: string | null,
  sort?: NameSort,
): Promise<OrganizationsPageResponse> => {
  const response = await fetchConnectionsPage<OrganizationsPageResponse>(
    "/connections/organizations",
    entity,
    limit,
    { cursor, sort },
  );
  return response.data;
};

/**
 * Loads one members page for organization entities.
 *
 * @throws AxiosError If the request fails.
 */
export const fetchMembersPage = async (
  entity: EntityRef,
  limit: number,
  cursor?: string | null,
  sort?: NameSort,
): Promise<MembersPageResponse> => {
  const response = await fetchConnectionsPage<MembersPageResponse>(
    "/connections/members",
    entity,
    limit,
    { cursor, sort },
  );
  return response.data;
};

/**
 * Adds optional publication-year filters for publications pagination endpoints.
 * These parameters are intentionally not sent for other `/connections/*` endpoints.
 */
function appendPublicationsYearParams(
  params: URLSearchParams,
  options: PublicationsPageOptions | undefined,
): void {
  if (options?.publicationYearFrom != null) {
    params.append("publication_year_from", String(options.publicationYearFrom));
  }
  if (options?.publicationYearTo != null) {
    params.append("publication_year_to", String(options.publicationYearTo));
  }
}

/**
 * Shared paginator request builder for `/connections/*` endpoints.
 *
 * @throws AxiosError If the backend call fails.
 */
const fetchConnectionsPage = <T>(
  endpoint: string,
  entity: EntityRef,
  limit: number,
  options?: NameSortPageOptions | PublicationsPageOptions,
) => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  params.append("entity_type", entity.type);
  params.append("limit", limit.toString());
  if (options?.cursor != null) params.append("cursor", options.cursor);
  if (options?.sort != null) params.append("sort", options.sort);
  if (endpoint === "/connections/publications") {
    appendPublicationsYearParams(
      params,
      options as PublicationsPageOptions | undefined,
    );
  }
  return api.get<T>(`${endpoint}?${params.toString()}`);
};

export const fetchHighlights = async (entity: EntityRef): Promise<HighlightsResponse> => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  params.append("entity_type", entity.type);
  const response = await api.get<HighlightsResponse>(`/connections/highlights?${params.toString()}`);
  return response.data;
};

/**
 * Resolves the canonical entity label for a route `{type}/{id}` pair.
 *
 * @throws AxiosError If the entity lookup fails (e.g. not found or backend unavailable).
 */
export async function getEntity(type: string, id: string): Promise<EntityRef> {
  const params = new URLSearchParams();
  params.append("entity_type", type);
  params.append("entity_id", id);
  const response = await api.get<string>(`/entity?${params.toString()}`);
  return { id: id, type: type as EntityType, label: response.data };
}

export default api;
