# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for the centralised prompts module: enum completeness, prompt templates,
label integrity, and LLM option mappings."""

import pytest  # noqa: F401

from app.prompts import (
    HYDE_CONTEXT_BLOCK_TEMPLATE,
    HYDE_PROMPT,
    LABELS,
    LANGUAGE_ADJECTIVES,
    LANGUAGE_PROMPT,
    LAYMAN_ORGANIZATION_NARRATIVE_SUFFIX,
    PIPELINE_INCLUDE_SUMMARY,
    PIPELINE_LLM_OPTS,
    PIPELINE_PROMPTS,
    SUMMARY_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT_DEFAULT,
    SUMMARY_SYSTEM_PROMPT_NARRATIVE,
    SUMMARY_SYSTEM_PROMPT_NARRATIVE_ORGANIZATION,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_RANKED,
    PipelineLabels,
    PipelineName,
    pipeline_includes_summary,
    summary_system_prompt_for,
)


class TestPipelineName:
    def test_all_pipelines_defined(self):
        names = set(PipelineName)
        assert names == {
            PipelineName.laymanSummary,
            PipelineName.cv,
            PipelineName.topOrganizations,
            PipelineName.topCollaborators,
            PipelineName.recentPublications,
            # Topic/alias pipelines — defined in section 2 of pipeline-stappen-en-pipelines.md.
            PipelineName.recentPublicationsByTopic,
            PipelineName.outputMatchingOnSubject,
            PipelineName.topResearchTopics,
            PipelineName.topExternalCollaborationsOnSubject,
            PipelineName.externalCollaborationPartners,
            PipelineName.topicExperts,
        }

    def test_values_are_lowercase(self):
        for p in PipelineName:
            assert p.value == p.name.lower()


class TestPipelinePromptsCompleteness:
    def test_every_pipeline_has_a_prompt(self):
        for name in PipelineName:
            assert name in PIPELINE_PROMPTS, f"Missing prompt for {name}"
            assert isinstance(PIPELINE_PROMPTS[name], str)
            assert len(PIPELINE_PROMPTS[name]) > 20

    def test_every_pipeline_has_llm_opts(self):
        for name in PipelineName:
            assert name in PIPELINE_LLM_OPTS, f"Missing LLM opts for {name}"
            opts = PIPELINE_LLM_OPTS[name]
            assert "temperature" in opts

    def test_no_extra_keys_in_prompts(self):
        assert set(PIPELINE_PROMPTS.keys()) == set(PipelineName)

    def test_no_extra_keys_in_llm_opts(self):
        assert set(PIPELINE_LLM_OPTS.keys()) == set(PipelineName)

    def test_every_pipeline_has_include_summary_flag(self):
        for name in PipelineName:
            assert name in PIPELINE_INCLUDE_SUMMARY, f"Missing summary flag for {name}"
            assert isinstance(PIPELINE_INCLUDE_SUMMARY[name], bool)

    def test_no_extra_keys_in_include_summary(self):
        assert set(PIPELINE_INCLUDE_SUMMARY.keys()) == set(PipelineName)

    def test_pipeline_includes_summary_defaults_unknown_to_true(self):
        # Unknown names fall back to True so the always-on legacy behaviour
        # is preserved if a new pipeline is registered before the map is
        # updated.
        assert pipeline_includes_summary("not-a-real-pipeline") is True  # type: ignore[arg-type]

    def test_pipeline_includes_summary_matches_map(self):
        # Sanity check that the helper just reads the map; protects against
        # accidental drift between the function and the data.
        for name in PipelineName:
            assert pipeline_includes_summary(name) == PIPELINE_INCLUDE_SUMMARY[name]


class TestLanguageAdjectives:
    def test_en_and_nl_present(self):
        assert "en" in LANGUAGE_ADJECTIVES
        assert "nl" in LANGUAGE_ADJECTIVES

    def test_values_are_lowercase_words(self):
        for lang, adj in LANGUAGE_ADJECTIVES.items():
            assert adj.isalpha()
            assert adj == adj.lower()


class TestLabels:
    def test_labels_is_dataclass_instance(self):
        assert isinstance(LABELS, PipelineLabels)

    def test_all_fields_are_nonempty_strings(self):
        import dataclasses

        for field in dataclasses.fields(LABELS):
            value = getattr(LABELS, field.name)
            assert isinstance(value, str), f"{field.name} is not a string"
            assert len(value) > 0, f"{field.name} is empty"


class TestPromptTemplates:
    def test_cv_prompt_requires_single_collaborations_group(self):
        cv_prompt = PIPELINE_PROMPTS[PipelineName.cv].lower()
        assert "one combined list" in cv_prompt
        assert "do not split" in cv_prompt

    def test_hyde_prompt_has_required_placeholders(self):
        assert "{entity_type}" in HYDE_PROMPT
        assert "{entity_label}" in HYDE_PROMPT
        assert "{context_block}" in HYDE_PROMPT

    def test_hyde_prompt_formats_without_error(self):
        result = HYDE_PROMPT.format(
            entity_type="person",
            entity_label="John Doe",
            context_block="",
        )
        assert "person" in result
        assert "John Doe" in result

    def test_hyde_context_block_template_has_placeholders(self):
        assert "{entity_type}" in HYDE_CONTEXT_BLOCK_TEMPLATE
        assert "{titles}" in HYDE_CONTEXT_BLOCK_TEMPLATE

    def test_language_prompt_has_placeholder(self):
        assert "{language}" in LANGUAGE_PROMPT

    def test_language_prompt_formats(self):
        result = LANGUAGE_PROMPT.format(language="dutch")
        assert "dutch" in result.lower()

    def test_system_prompt_is_nonempty(self):
        assert len(SYSTEM_PROMPT) > 100

    def test_system_prompt_ranked_is_shorter_than_full(self):
        assert len(SYSTEM_PROMPT_RANKED) < len(SYSTEM_PROMPT)

    def test_summary_system_prompt_mentions_bullet_points(self):
        # Default phase-2 prompt stays bullet-style for list/topic answers.
        assert "bullet" in SUMMARY_SYSTEM_PROMPT_DEFAULT.lower()
        assert SUMMARY_SYSTEM_PROMPT == SUMMARY_SYSTEM_PROMPT_DEFAULT

    def test_summary_system_prompt_narrative_preserves_framing(self):
        low = SUMMARY_SYSTEM_PROMPT_NARRATIVE.lower()
        assert "bullet" in low
        assert "same angle" in low
        assert "named researcher" in low
        assert "same language" in low

    def test_layman_organization_suffix_targets_portfolio_narrative(self):
        low = LAYMAN_ORGANIZATION_NARRATIVE_SUFFIX.lower()
        assert "organisation" in low
        assert "single-paper" in low or "single paper" in low
        assert "invent" in low
        assert "main themes" not in low

    def test_summary_system_prompt_narrative_organization(self):
        low = SUMMARY_SYSTEM_PROMPT_NARRATIVE_ORGANIZATION.lower()
        assert "bullet" in low
        assert "research organisation" in low
        assert "single publication" in low

    def test_summary_system_prompt_for_narrative_pipelines(self):
        assert summary_system_prompt_for(PipelineName.laymanSummary) is SUMMARY_SYSTEM_PROMPT_NARRATIVE
        assert summary_system_prompt_for(PipelineName.laymanSummary, entity_type="person") is (
            SUMMARY_SYSTEM_PROMPT_NARRATIVE
        )
        assert summary_system_prompt_for(PipelineName.laymanSummary, entity_type="organization") is (
            SUMMARY_SYSTEM_PROMPT_NARRATIVE_ORGANIZATION
        )
        assert summary_system_prompt_for(PipelineName.cv) is SUMMARY_SYSTEM_PROMPT_NARRATIVE

    def test_summary_system_prompt_for_default_pipelines(self):
        assert summary_system_prompt_for(PipelineName.recentPublications) is SUMMARY_SYSTEM_PROMPT_DEFAULT
        assert summary_system_prompt_for(PipelineName.outputMatchingOnSubject) is SUMMARY_SYSTEM_PROMPT_DEFAULT
