# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import TypedDict

from pydantic import BaseModel, Field

from app.schemas.connections import EntityType


# TypedDicts are used for the LLM payload rather than Pydantic models because the payload
# is serialised directly by httpx (json=payload) and never needs validation on the way in.
class LLMMessage(TypedDict):
    role: str
    content: str


class LLMOptions(TypedDict, total=False):
    # num_predict: maximum tokens the model will generate in its reply.
    # num_ctx: total context window size (input + output tokens combined).
    # Remaining fields are per-pipeline sampling presets (see app.config.LLM_OPTS_*)
    # merged into the options dict by the router. total=False marks all keys as optional
    # so callers can build options incrementally without defining every knob.
    num_predict: int
    num_ctx: int
    temperature: float
    top_k: int
    top_p: float
    repeat_penalty: float


class LLMPayload(TypedDict):
    model: str
    messages: list[LLMMessage]
    stream: bool
    options: LLMOptions
    # Toggles a reasoning model's chain-of-thought (streamed in message.thinking). For grounded
    # context-only answering we send think=False so the hidden reasoning pass doesn't add latency;
    # Ollama ignores this for non-thinking models (e.g. gemma4), so it is safe to always send.
    think: bool
    # Ollama keep-alive: -1 pins the model in VRAM so it doesn't cold-reload between requests.
    keep_alive: int


# EntityRef is sent by the frontend in the pipeline request body.
# It carries just enough information to identify the entity and seed the LLM context —
# the full graph data is fetched server-side using the id.
class EntityRef(BaseModel):
    # Length caps are abuse protection: these fields flow into Cypher parameters
    # and the LLM prompt, and no real identifier or display name approaches them.
    id: str = Field(max_length=256)
    type: EntityType
    # label is the human-readable display name, used only in the LLM system prompt.
    label: str = Field(max_length=512)

    def context_text(self) -> str:
        """One-line entity description prepended to every LLM user prompt."""
        return f"The following user query is related to a {self.type} named '{self.label}'."


class PipelineRequest(BaseModel):
    entity: EntityRef
    language: str = Field(default="en", max_length=16)
    # Optional publication-year filter mirroring the right-panel filter on the frontend.
    # Applied to graph queries and vector-search post-filter so the LLM sees only
    # publications that would be visible under the user's current view.
    publication_year_from: int | None = None
    publication_year_to: int | None = None
    # Optional topic the user wants to focus the prompt on (e.g. "machine learning").
    # When set, it is appended to the user prompt so the LLM narrows its answer accordingly.
    topic: str | None = Field(default=None, max_length=200)
    # Optional model override; when omitted the server default (settings.CHAT_MODEL) is used.
    model: str | None = Field(default=None, max_length=100)
    # Reasoning toggle. True/False is an explicit tester choice (the demo-mode header
    # switch); None (regular installs never send the field) lets the server decide per
    # pipeline via `app.prompts.PIPELINE_THINKING`.
    think: bool | None = Field(default=None)
