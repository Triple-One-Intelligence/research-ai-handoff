## `test_topic_mining_pipelines.py`

Source: `api/tests/unit/pipelines/pipelines/test_topic_mining_pipelines.py`

### What it tests

End-to-end `build_user_prompt` tests for the topic-mining and subject-scoped pipelines:

#### `OutputMatchingOnSubjectPipeline`

- **With topic + vector hits**: filters publications by subject, includes only matched publications in the prompt, appends "Focus specifically on the topic" clause.
- **Empty/None topic**: short-circuits to "No publications found." fallback; vector retrieval is never called.

#### `TopResearchTopicsPipeline`

- **Below abstract threshold**: uses titles-and-abstracts mode; verifies `state.debug["evidence_mode"]` is `"titles_and_abstracts"` and `state.sources` matches Document block count with correct DOIs.

#### `TopExternalCollaborationsOnSubjectPipeline`

- **Empty topic**: returns "No external collaborators" fallback without any retrieval.
- **With topic**: filters publications, aggregates partners from matched publications, produces a ranked list with bold-formatted titles in the prompt.

### How it is implemented

- Full pipeline instantiation with mock dependencies.
- `OutputMatchingOnSubjectPipeline` uses `mock_ai_service.get_similar_publications` for topic-vector filtering.
- `TopResearchTopicsPipeline` uses `mock_publications_repo.find_abstracts_by_doi` and verifies `state.sources` alignment.
- `TopExternalCollaborationsOnSubjectPipeline` combines vector filtering with partner aggregation.
- Asserts on prompt content, debug state metadata, and mock call status.

### Value it adds

- **Documents the subject-scoped pipeline family**: these pipelines combine G1 filtering with specialized output formats — tests make the composition explicit.
- **Protects source citation alignment**: `state.sources` must align with Document blocks in the prompt; misalignment breaks frontend citation highlighting.
- **Validates empty-topic safeguards**: prevents unnecessary AI calls and ensures safe fallback text when no topic is specified.
- **Locks in evidence mode metadata**: the debug panel and frontend depend on `evidence_mode` to display the correct UI state.

### Coverage assessment

**Rating: Moderate — key paths covered but limited scenario diversity.**

| Pipeline | Happy path | Empty/Fallback |
|----------|:---:|:---:|
| OutputMatchingOnSubject | Tested | Tested |
| TopResearchTopics | Tested (below threshold) | — |
| TopExternalCollabsOnSubject | Tested (person + org entity) | Tested |
| TopResearchTopics above threshold (titles-only) | Good |
| OutputMatching zero vector hits | Good |

### Production file coverage

Line coverage from the full unit suite (`pytest tests/unit --cov=app`):

| File | Line coverage |
|------|---------------|
| `app/pipelines/pipelines/output_matching.py` | 100.0% |
| `app/pipelines/pipelines/top_topics.py` | 100.0% |
| `app/pipelines/pipelines/top_external_on_subject.py` | 100.0% |
| `app/pipelines/pipelines/external_partners.py` | 90.2% |

_Percentages are for the whole unit suite, not this test module alone._

### Test inventory

- `TestOutputMatchingOnSubjectPipeline` (3): filter+include, zero hits notice, empty topic
- `TestTopResearchTopicsPipeline` (3): below threshold, **above** threshold, empty topic fallback
- `TestTopExternalCollaborationsOnSubjectPipeline` (3): person with topic, organization with topic, empty topic

**Total: 9 tests.**

