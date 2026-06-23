// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import axios from "axios";
import type {
  AutocompleteApiSuggestion,
  EntitySuggestion,
  EntityRef,
  ConnectionsResponse,
  ConnectionsCountsResponse,
  HighlightsResponse,
  CollaboratorsPageResponse,
  PublicationsPageResponse,
  OrganizationsPageResponse,
  MembersPageResponse,
  NameSort,
  PublicationsSort,
  EntityType,
  PersonInfo,
  PublicationDetails,
} from "./types/types";
import { showErrorToast } from "./toast";

// Single source of truth for the API base URL
export const API_BASE = import.meta.env.VITE_API_URL || "/api";

// Pattern: Singleton — single shared axios instance for all API calls
const api = axios.create({
  baseURL: API_BASE,
});

// Global error interceptor: shows a toast for failed API calls unless the request set
// `skipErrorToast: true` (used for /connections/* where the RightPanel shows inline errors).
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
    // Externals are findable but marked; `extra` renders as the second line.
    extra: suggestion.is_internal === false ? "external" : undefined,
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
    { skipErrorToast: true },
  );
  return response.data;
};

export type NameSortPageOptions = { cursor?: string | null; sort?: NameSort; nameFilter?: string; internal?: boolean };

/** Only `/connections/publications` accepts publication year bounds and title filter. */
export type PublicationsPageOptions = {
  cursor?: string | null;
  sort?: PublicationsSort;
  publicationYearFrom?: number;
  publicationYearTo?: number;
  titleFilter?: string;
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
  nameFilter?: string,
  internal?: boolean,
): Promise<CollaboratorsPageResponse> => {
  const response = await fetchConnectionsPage<CollaboratorsPageResponse>(
    "/connections/collaborators",
    entity,
    limit,
    { cursor, sort, nameFilter, internal },
  );
  return response.data;
};

/**
 * Loads one publications page, optionally constrained by publication year bounds and title filter.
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
  titleFilter?: string,
): Promise<PublicationsPageResponse> => {
  const response = await fetchConnectionsPage<PublicationsPageResponse>(
    "/connections/publications",
    entity,
    limit,
    { cursor, sort, publicationYearFrom, publicationYearTo, titleFilter },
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
  nameFilter?: string,
  internal?: boolean,
): Promise<OrganizationsPageResponse> => {
  const response = await fetchConnectionsPage<OrganizationsPageResponse>(
    "/connections/organizations",
    entity,
    limit,
    { cursor, sort, nameFilter, internal },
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
  nameFilter?: string,
): Promise<MembersPageResponse> => {
  const response = await fetchConnectionsPage<MembersPageResponse>(
    "/connections/members",
    entity,
    limit,
    { cursor, sort, nameFilter },
  );
  return response.data;
};

/**
 * Fetches capped section counts so the right-panel badges can show real numbers
 * (e.g. "47" or "500+") instead of the placeholder "10+". Refire on filter change
 * — the publications count is filter-aware on the backend.
 *
 * @throws AxiosError If the request fails.
 */
export const fetchConnectionsCounts = async (
  entity: EntityRef,
  publicationYearFrom?: number,
  publicationYearTo?: number,
  filters?: {
    peopleNameFilter?: string;
    publicationsTitleFilter?: string;
    organizationsNameFilter?: string;
  },
): Promise<ConnectionsCountsResponse> => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  params.append("entity_type", entity.type);
  if (publicationYearFrom != null) {
    params.append("publication_year_from", String(publicationYearFrom));
  }
  if (publicationYearTo != null) {
    params.append("publication_year_to", String(publicationYearTo));
  }
  if (filters?.peopleNameFilter) {
    params.append("people_name_filter", filters.peopleNameFilter);
  }
  if (filters?.publicationsTitleFilter) {
    params.append("publications_title_filter", filters.publicationsTitleFilter);
  }
  if (filters?.organizationsNameFilter) {
    params.append("organizations_name_filter", filters.organizationsNameFilter);
  }
  const response = await api.get<ConnectionsCountsResponse>(
    `/connections/counts?${params.toString()}`,
  );
  return response.data;
};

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
    const pubOptions = options as PublicationsPageOptions | undefined;
    if (pubOptions?.publicationYearFrom != null)
      params.append("publication_year_from", String(pubOptions.publicationYearFrom));
    if (pubOptions?.publicationYearTo != null)
      params.append("publication_year_to", String(pubOptions.publicationYearTo));
    if (pubOptions?.titleFilter)
      params.append("title_filter", pubOptions.titleFilter);
  } else {
    const nameOptions = options as NameSortPageOptions | undefined;
    if (nameOptions?.nameFilter)
      params.append("name_filter", nameOptions.nameFilter);
    if (nameOptions?.internal != null)
      params.append("internal", String(nameOptions.internal));
  }
  return api.get<T>(`${endpoint}?${params.toString()}`, { skipErrorToast: true });
};

export const fetchHighlights = async (entity: EntityRef): Promise<HighlightsResponse> => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  params.append("entity_type", entity.type);
  const response = await api.get<HighlightsResponse>(
    `/connections/highlights?${params.toString()}`,
    { skipErrorToast: true },
  );
  return response.data;
};

/**
 * Resolves the canonical entity label for a route `{type}/{id}` pair.
 *
 * @throws AxiosError If the entity lookup fails (e.g. not found or backend unavailable).
 */
export async function getEntity(
  type: string,
  id: string,
  config?: { skipErrorToast?: boolean },
): Promise<EntityRef> {
  const params = new URLSearchParams();
  params.append("entity_type", type);
  params.append("entity_id", id);
  const response = await api.get<string>(`/entity?${params.toString()}`, config);
  return { id: id, type: type as EntityType, label: response.data };
}

/**
 * Fetches small profile info (department, faculty, ORCID, …) for a person entity.
 *
 * @throws AxiosError If the lookup fails. The toast interceptor surfaces the error;
 *   callers should swallow rejections when the card is non-essential UI.
 */
// Module-level cache: stores the in-flight or resolved promise per DOI so subsequent
// calls for the same DOI return the cached result without a second network request.
// On error the entry is removed so the next call retries.
const _publicationDetailsCache = new Map<string, Promise<PublicationDetails>>();

/**
 * Fetches full publication details (title, year, category, abstract, authors) for a DOI.
 * Results are cached in memory for the session lifetime.
 *
 * @throws AxiosError If the backend returns a non-2xx response (after cache miss).
 */
export const fetchPublicationDetails = (doi: string): Promise<PublicationDetails> => {
  const cached = _publicationDetailsCache.get(doi);
  if (cached) return cached;
  const promise = api
    .get<PublicationDetails>(`/connections/publication?doi=${encodeURIComponent(doi)}`)
    .then((r) => r.data)
    .catch((err) => {
      _publicationDetailsCache.delete(doi);
      return Promise.reject(err);
    });
  _publicationDetailsCache.set(doi, promise);
  return promise;
};

export type OrgInfo = { name: string | null; is_uu: boolean };

/** Minimal organisation info (name + UU flag) for the external-org notice. */
export const fetchOrgInfo = async (entity: EntityRef): Promise<OrgInfo> => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  const response = await api.get<OrgInfo>(`/entity/orginfo?${params.toString()}`);
  return response.data;
};

export const fetchPersonInfo = async (entity: EntityRef): Promise<PersonInfo> => {
  const params = new URLSearchParams();
  params.append("entity_id", entity.id);
  params.append("entity_type", entity.type);
  const response = await api.get<PersonInfo>(`/entity/info?${params.toString()}`);
  return response.data;
};

export type ModelOption = {
  id: string;
  label: string;
  supports_thinking?: boolean;
  /** Lineage badge for the picker: the current product model vs. the previous one. */
  generation?: 'new' | 'old' | null;
};

export const fetchModels = async (): Promise<ModelOption[]> => {
  const response = await api.get<ModelOption[]>('/models');
  return response.data;
};

export type AppConfig = {
  /** Demo deployments expose tester controls (model picker, thinking/debug switches). */
  demo_mode: boolean;
  /** True while a re-harvest is rebuilding the graph; switches the banner message. */
  harvesting?: boolean;
  /** Allow-list of prompt (use-case) types to show in the tray; null/absent = show all. */
  enabled_prompts?: string[] | null;
  /** Whether the prompt popup shows the free-text topic keyword field. Absent = show it. */
  topic_keyword_enabled?: boolean;
};

export const fetchAppConfig = async (): Promise<AppConfig> => {
  const response = await api.get<AppConfig>('/config', { skipErrorToast: true } as object);
  return response.data;
};

export default api;
