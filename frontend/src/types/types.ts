// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

export type EntityType = "person" | "organization";

export type PromptType =
  | "executiveSummary"
  | "laymanSummary"
  | "topOrganizations"
  | "topCollaborators"
  | "recentPublications"
  | "cv";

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
};

/** Sort for collaborator, member, and organization name lists (connections API). */
export type NameSort = "name_asc" | "name_desc";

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
};

export type OrganizationRef = {
  organization_id: string;
  name: string;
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
