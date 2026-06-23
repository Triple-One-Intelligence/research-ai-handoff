// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

export type EntityType = "person" | "organization";

// Path segment sent to POST /pipeline/{promptType}. Values mirror the backend
// `PipelineName` StrEnum (lower-cased name of each enum member). Adding a value
// here is required to expose a new pipeline in the prompt tray.
export type PromptType =
  | "laymansummary"
  | "toporganizations"
  | "topcollaborators"
  | "recentpublications"
  | "cv"
  // Topic-focused and alias pipeline ids (see docs/pipeline-stappen-en-pipelines.md, sectie 2).
  | "outputmatchingonsubject"
  | "topresearchtopics"
  | "externalcollaborationpartners"
  | "topicexperts";

// Normalized frontend representation for a backend entity.
// - `id` is the backend identifier (author_id / organization_id)
// - `type` tells us which identifier field it came from
// - `label` is what we show in the UI
export type EntityRef = {
  id: string;
  type: EntityType;
  label: string;
  extra?: string;
};

// Currently identical to `EntityRef`, but kept as a separate semantic alias
// because "suggestions" may eventually carry additional UI-only metadata.
export type EntitySuggestion = EntityRef;

export type AutocompleteApiSuggestion = {
  id: string;
  type: EntityType;
  name: string;
  /** False = external (non-UU) entity; shown with an "external" hint in the dropdown. */
  is_internal?: boolean;
};

/** Sort for collaborator, member, and organization name lists (connections API). */
export type NameSort = "name_asc" | "name_desc" | "outputs_desc" | "shared_desc" | "recent_desc";

/** Sort for publication lists (connections API). */
export type PublicationsSort =
  | "year_desc"
  | "year_asc"
  | "title_asc"
  | "title_desc";

// --- Connections response types ---

export type PersonRef = {
  author_id: string;
  name: string;
  /** True = internal colleague, False = external collaborator, null = unknown */
  is_internal?: boolean | null;
  /** Affiliation of an external person. Null/undefined means incomplete profile (non-clickable). */
  external_organization?: string | null;
  /** Shared-publication count with the viewed entity (ranked collaborator lists only). */
  shared_outputs?: number | null;
  /** Most recent year of a shared publication (ranked collaborator lists only). */
  last_collaboration_year?: number | null;
};

export type OrganizationRef = {
  organization_id: string;
  name: string;
  /** True = UU-affiliated org (clickable), False/undefined = external org (non-clickable) */
  is_internal?: boolean;
  /** PART_OF ancestor chain, nearest first (e.g. ["Faculteit REBO", "Universiteit Utrecht"]). */
  parents?: string[] | null;
  org_type?: string | null;
  country?: string | null;
  /** True when at least one affiliation period with this organisation is current. */
  is_current?: boolean | null;
  /** Hierarchy direction on org pages: listed org is a sub-unit of the viewed one,
   *  its parent, or a partner connected via shared researchers. Null on person pages. */
  relation?: 'subunit' | 'parent' | 'partner' | null;
};

export type PublicationVersion = {
  doi: string;
  year?: number;
  category?: string;
};

export type Publication = {
  doi: string;
  title?: string;
  year?: number;
  category?: string;
  versions?: PublicationVersion[];
};

export type PublicationDetails = {
  doi: string;
  title?: string;
  year?: number;
  category?: string;
  abstract?: string;
  authors: string[];
};

export type Member = {
  author_id: string;
  name: string;
};

export type ConnectionsResponse = {
  entity_id: string;
  entity_type: EntityType;
  collaborators: PersonRef[];
  publications: Publication[];
  organizations: OrganizationRef[];
  members: Member[];
  collaborators_cursor: string | null;
  publications_cursor: string | null;
  organizations_cursor: string | null;
  members_cursor: string | null;
};

export type HighlightsResponse = {
  organizations: OrganizationRef[];
  people: PersonRef[];
};

export type AffiliationPeriod = {
  name: string;
  start: string | null;
  end: string | null;
  current: boolean;
  is_uu: boolean;
};

export type PersonInfo = {
  author_id: string;
  name: string;
  departments: string[];
  is_uu: boolean;
  organization: string | null;
  orcid: string | null;
  openalex_id: string | null;
  /** OpenAlex display name when it differs from the canonical Pure name (enrichment). */
  name_variant?: string | null;
  n_outputs?: number | null;
  scopus_id?: string | null;
  isni?: string | null;
  /** Per-period affiliation history, current first then most recently ended. */
  affiliations?: AffiliationPeriod[];
};

// --- Per-type paginated responses (cursor pagination skeleton) ---

export type CollaboratorsPageResponse = {
  entity_id: string;
  entity_type: EntityType;
  collaborators: PersonRef[];
  cursor: string | null;
};

export type PublicationsPageResponse = {
  entity_id: string;
  entity_type: EntityType;
  publications: Publication[];
  cursor: string | null;
};

export type OrganizationsPageResponse = {
  entity_id: string;
  entity_type: EntityType;
  organizations: OrganizationRef[];
  cursor: string | null;
};

export type MembersPageResponse = {
  entity_id: string;
  entity_type: EntityType;
  members: Member[];
  cursor: string | null;
};

// --- RightPanel internal types ---

export type LoadError = { message: string | null };

export type CursorSetter = (cursor: string | null) => void;
export type BoolSetter = (value: boolean) => void;
export type SectionKey = "people" | "publications" | "organizations";
export type SectionState = {
  nextCursor: string | null;
  hasMore: boolean;
  loading: boolean;
};

export type PrefetchSlots = {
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

/**
 * Per-section size returned by `/connections/counts`.
 *
 * `capped: true` means the real count is at least `count + 1` — the cypher
 * short-circuits at a server-side cap so even huge orgs don't enumerate.
 * The badge then shows `{count}+` (e.g. "500+") instead of an exact number.
 */
export type SectionCount = {
  count: number;
  capped: boolean;
};

export type ConnectionsCountsResponse = {
  entity_id: string;
  entity_type: EntityType;
  collaborators: SectionCount;
  publications: SectionCount;
  organizations: SectionCount;
  members: SectionCount;
};
