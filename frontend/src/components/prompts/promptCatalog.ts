// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { EntityType, PromptType } from "../../types/types";

// The four high-level buckets shown as cards in the tray. Each id matches a
// key under "prompts.categories" in the locale files.
export type PromptCategoryId =
  | "profiles"
  | "collaborations"
  | "publications"
  | "general";

// Per-category metadata. The keys are referenced via the i18n catalog so
// localized titles/descriptions can be swapped without touching this file.
export type PromptCategoryDef = {
  id: PromptCategoryId;
  labelKey: string;
  descriptionKey: string;
};

// Topic mode of a single prompt:
// - undefined   -> the prompt ignores the topic field entirely
// - "required"  -> the prompt cannot run without a non-empty topic value
// - "optional"  -> the prompt can run without a topic but may use it if given
export type PromptTopicMode = "required" | "optional" | undefined;

// Definition of one selectable prompt inside a category.
export type PromptOption = {
  type: PromptType;
  category: PromptCategoryId;
  labelKey: string;
  tooltipKey: string;
  topic?: PromptTopicMode;
};

// Ordered list of categories shown to the user. The order here drives the
// order of buttons in the tray.
export const PROMPT_CATEGORIES: PromptCategoryDef[] = [
  {
    id: "profiles",
    labelKey: "prompts.categories.profiles",
    descriptionKey: "prompts.categories.profilesDescription",
  },
  {
    id: "collaborations",
    labelKey: "prompts.categories.collaborations",
    descriptionKey: "prompts.categories.collaborationsDescription",
  },
  {
    id: "publications",
    labelKey: "prompts.categories.publications",
    descriptionKey: "prompts.categories.publicationsDescription",
  },
  {
    id: "general",
    labelKey: "prompts.categories.general",
    descriptionKey: "prompts.categories.generalDescription",
  },
];

// Person-entity catalog: prompts grouped by category. `cv` is person-only
// (the backend returns 400 for organizations).
const PERSON_PROMPTS: PromptOption[] = [
  {
    type: "laymansummary",
    category: "profiles",
    labelKey: "prompts.laymanSummary",
    tooltipKey: "prompts.tooltips.laymanSummary",
    topic: "optional",
  },
  {
    type: "cv",
    category: "profiles",
    labelKey: "prompts.cv",
    tooltipKey: "prompts.tooltips.cv",
    topic: "optional",
  },
  {
    // Topic is intentionally omitted: the ranked rows for this prompt come
    // from graph relationships (FetchRankedCollaboratingOrganizationsForPerson),
    // not from publication content, and the backend cannot currently filter
    // those rows by topic. Until the Cypher layer surfaces per-publication
    // coauthor / org edges we hide the topic input here so the UI does not
    // promise filtering we cannot deliver.
    type: "toporganizations",
    category: "collaborations",
    labelKey: "prompts.topOrganizations",
    tooltipKey: "prompts.tooltips.topOrganizations",
  },
  {
    // Same reasoning as topOrganizations: the ranked coauthor list comes
    // from the graph, not from filtered publications, so a topic input here
    // would advertise filtering the backend cannot honour.
    type: "topcollaborators",
    category: "collaborations",
    labelKey: "prompts.topCollaborators",
    tooltipKey: "prompts.tooltips.topCollaborators",
  },
  {
    type: "externalcollaborationpartners",
    category: "collaborations",
    labelKey: "prompts.externalCollaborationPartners",
    tooltipKey: "prompts.tooltips.externalCollaborationPartners",
  },
  {
    type: "recentpublications",
    category: "publications",
    labelKey: "prompts.recentPublications",
    tooltipKey: "prompts.tooltips.recentPublications",
    topic: "optional",
  },
  {
    type: "outputmatchingonsubject",
    category: "publications",
    labelKey: "prompts.outputMatchingOnSubject",
    tooltipKey: "prompts.tooltips.outputMatchingOnSubject",
    topic: "required",
  },
  {
    type: "topresearchtopics",
    category: "publications",
    labelKey: "prompts.topResearchTopics",
    tooltipKey: "prompts.tooltips.topResearchTopics",
  },
];

// Organization catalog: mirror the person list but swap two prompt labels to
// the org-flavoured copy and drop the person-only `cv` pipeline.
const ORG_PROMPTS: PromptOption[] = [
  {
    type: "laymansummary",
    category: "profiles",
    labelKey: "prompts.laymanSummary",
    tooltipKey: "prompts.tooltips.laymanSummary",
    topic: "optional",
  },
  {
    // Topic intentionally omitted (see PERSON_PROMPTS rationale above): the
    // organisation-flavoured ranking still comes from graph relationships
    // (FetchRankedRelatedOrganizationsForOrganization), not publications.
    type: "toporganizations",
    category: "collaborations",
    labelKey: "prompts.topOrganizationsOrganization",
    tooltipKey: "prompts.tooltips.topOrganizationsOrganization",
  },
  {
    // Topic intentionally omitted (see PERSON_PROMPTS rationale above).
    type: "topcollaborators",
    category: "collaborations",
    labelKey: "prompts.topCollaboratorsOrganization",
    tooltipKey: "prompts.tooltips.topCollaboratorsOrganization",
  },
  {
    type: "externalcollaborationpartners",
    category: "collaborations",
    labelKey: "prompts.externalCollaborationPartners",
    tooltipKey: "prompts.tooltips.externalCollaborationPartners",
  },
  {
    type: "recentpublications",
    category: "publications",
    labelKey: "prompts.recentPublications",
    tooltipKey: "prompts.tooltips.recentPublications",
    topic: "optional",
  },
  {
    type: "outputmatchingonsubject",
    category: "publications",
    labelKey: "prompts.outputMatchingOnSubject",
    tooltipKey: "prompts.tooltips.outputMatchingOnSubject",
    topic: "required",
  },
  {
    type: "topresearchtopics",
    category: "publications",
    labelKey: "prompts.topResearchTopics",
    tooltipKey: "prompts.tooltips.topResearchTopics",
  },
  // Organisation-only: ranks members by semantic match between topic and their publications.
  {
    type: "topicexperts",
    category: "publications",
    labelKey: "prompts.topicExperts",
    tooltipKey: "prompts.tooltips.topicExperts",
    topic: "required",
  },
];

/**
 * Look up the prompts catalog for a given entity type. Org entities skip
 * the person-only `cv` pipeline (rejected by the backend with 400).
 */
export function getPromptsForEntity(entityType: EntityType | undefined): PromptOption[] {
  return entityType === "organization" ? ORG_PROMPTS : PERSON_PROMPTS;
}

/**
 * Group a flat prompts list by category id, preserving the order in
 * PROMPT_CATEGORIES and the order within the original list.
 */
export function groupPromptsByCategory(
  prompts: PromptOption[],
): Map<PromptCategoryId, PromptOption[]> {
  const grouped = new Map<PromptCategoryId, PromptOption[]>();
  for (const category of PROMPT_CATEGORIES) {
    grouped.set(category.id, []);
  }
  for (const prompt of prompts) {
    const bucket = grouped.get(prompt.category);
    if (bucket) {
      bucket.push(prompt);
    }
  }
  return grouped;
}
