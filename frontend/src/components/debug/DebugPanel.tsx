// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { Fragment } from "react";
import "./DebugPanel.css";

// Dev-only debug panel. Rendered inline under each turn when VITE_DEBUG is set AND the
// backend emits a `debug` SSE event (PIPELINE_DEBUG=true). Sections use native <details>
// so the user expands only what they need. Most sections are collapsed by default to
// keep the panel short; Timings + Retrieval gate stay open because they carry the
// highest signal-per-pixel for diagnosing a response.
interface DebugPanelProps {
  info: Record<string, unknown> | null;
}

type Models = { final_answer?: string | null; hyde?: string | null; embedding?: string | null };

type TokenCounts = {
  system_prompt?: number;
  user_prompt?: number;
  total_input?: number;
  context_window?: number;
  reply_budget?: number;
};

type ScoreStats = { min?: number; mean?: number; max?: number };

type AuditRow = {
  doi?: string;
  title?: string | null;
  year?: number | string | null;
  score?: number | null;
  status?: "kept" | "dropped_score" | "dropped_year" | "dropped_cap" | string;
};

type Publication = {
  doi?: string;
  title?: string | null;
  year?: number | string | null;
  category?: string | null;
  abstract_present?: boolean;
  score?: number | null;
};

const fmtMs = (v: number | undefined) => (v == null ? "—" : `${Math.round(v)} ms`);
const fmtScore = (v: number | null | undefined) => (v == null ? "—" : v.toFixed(3));

const chipClass = (status: string | undefined) => {
  if (status === "kept") return "rag-debug-chip rag-debug-chip-kept";
  if (status && status.startsWith("dropped")) return "rag-debug-chip rag-debug-chip-dropped";
  return "rag-debug-chip rag-debug-chip-muted";
};

// Friendly labels for timing keys. Falls back to a de-snaked version of the raw key
// so new timings added server-side still render without a frontend change.
const TIMING_LABELS: Record<string, string> = {
  client_tfft_ms: "time to first token",
  hyde_generation_ms: "HyDE generation",
  embed_ms: "embed",
  vector_search_ms: "vector search",
  graph_fetch_ms: "graph fetch",
  pub_fetch_ms: "publications fetch",
  abstracts_fetch_ms: "abstracts fetch",
  budget_fit_ms: "budget fit",
};
const timingLabel = (k: string) =>
  TIMING_LABELS[k] ?? k.replace(/_ms$/, "").replace(/_/g, " ");

export const DebugPanel = ({ info }: DebugPanelProps) => {
  if (!info) return null;

  const models = (info.models as Models | undefined) ?? {};
  const finalModel = models.final_answer ?? (info.model as string | undefined) ?? "?";
  const publications = (info.publications as Publication[] | undefined) ?? [];
  const publicationsFound = (info.publications_found as number | undefined) ?? publications.length;
  const hydeUsed = Boolean(info.hyde_used);
  const timings = (info.timings as Record<string, number> | undefined) ?? {};
  const tokenCounts = (info.token_counts as TokenCounts | undefined) ?? {};
  const pubsStripped = info.pubs_stripped_from_budget as number | undefined;
  const totalMs = timings.context_build_total_ms;

  const clientTfftMs = timings.client_tfft_ms;

  const vectorRaw = info.vector_raw_count as number | undefined;
  const vectorKept = info.vector_kept_count as number | undefined;
  const vectorThreshold = info.vector_score_threshold as number | undefined;
  const scoreStats = (info.vector_score_stats as ScoreStats | undefined) ?? {};
  const audit = (info.vector_audit as AuditRow[] | undefined) ?? [];
  const embedCacheHit = info.embed_cache_hit as boolean | undefined;
  const hydeCacheHit = info.hyde_cache_hit as boolean | undefined;
  const rankedCount = info.ranked_list_count as number | undefined;
  // Pipeline id for the debug header: backend sends `prompt_type`; `pipeline` is a legacy alias.
  const pipelineLabel =
    ((info.pipeline as string | undefined) ?? (info.prompt_type as string | undefined)) ?? "unknown";

  // Status-strip fields — surfaced in a pill row directly under the summary so the
  // RAG state for this turn is readable at a glance without expanding any section.
  const language = info.language as string | undefined;
  const strategy = info.retrieval_strategy as string | undefined;
  const hydeReason = info.hyde_reason as string | undefined;
  const yearFilter = info.year_filter as { from?: number | null; to?: number | null } | undefined;
  const yearFilterActive =
    yearFilter != null && (yearFilter.from != null || yearFilter.to != null);

  // Human-readable strategy label + color tint. Keeps the JSON tag out of the UI so
  // readers don't need to know backend strings like "vector_hyde".
  const strategyChip = (() => {
    switch (strategy) {
      case "vector_hyde":
        return { label: "vector + HyDE", cls: "rag-debug-chip rag-debug-chip-accent" };
      case "vector_topic":
        return { label: "vector (topic)", cls: "rag-debug-chip rag-debug-chip-accent" };
      case "vector_global_topic":
        return { label: "vector (global topic)", cls: "rag-debug-chip rag-debug-chip-accent" };
      case "vector_topic_fallback_graph":
        return { label: "vector → graph fallback", cls: "rag-debug-chip rag-debug-chip-dropped" };
      case "graph_first":
        return { label: "graph-first", cls: "rag-debug-chip rag-debug-chip-kept" };
      case "graph_recent":
        return { label: "graph (recent)", cls: "rag-debug-chip rag-debug-chip-muted" };
      case "graph_ranked":
        return { label: "graph (ranked)", cls: "rag-debug-chip rag-debug-chip-muted" };
      case "graph_ranked_topic_hint":
        return { label: "graph (ranked, topic hint)", cls: "rag-debug-chip rag-debug-chip-muted" };
      case "topic_mined":
        return { label: "topic-mined", cls: "rag-debug-chip rag-debug-chip-kept" };
      case "canonical_topic":
        return { label: "canonical topic", cls: "rag-debug-chip rag-debug-chip-kept" };
      default:
        return { label: strategy ?? "?", cls: "rag-debug-chip rag-debug-chip-muted" };
    }
  })();

  // HyDE chip: one of three states — used (green), skipped with reason (red), or
  // not-applicable (grey). The tooltip carries the full reason from the backend.
  const hydeChip = (() => {
    if (hydeUsed) {
      const cacheSuffix = hydeCacheHit === true ? " (cache)" : "";
      return {
        label: `HyDE used${cacheSuffix}`,
        cls: "rag-debug-chip rag-debug-chip-kept",
        title: hydeReason ?? "HyDE generated a hypothetical abstract for vector search.",
      };
    }
    const reason = hydeReason ?? "";
    if (reason.startsWith("not applicable")) {
      return {
        label: "HyDE n/a",
        cls: "rag-debug-chip rag-debug-chip-muted",
        title: reason || "This pipeline does not use HyDE.",
      };
    }
    return {
      label: "HyDE skipped",
      cls: "rag-debug-chip rag-debug-chip-dropped",
      title: reason || "HyDE was not run for this request.",
    };
  })();

  const yearFilterChip = yearFilterActive
    ? {
        label: `year ${yearFilter?.from ?? "…"}–${yearFilter?.to ?? "…"}`,
        cls: "rag-debug-chip rag-debug-chip-accent",
      }
    : yearFilter !== undefined
      ? { label: "no year filter", cls: "rag-debug-chip rag-debug-chip-muted" }
      : null;

  // Only show "retrieval gate" when we actually ran vector search OR we have a ranked-list
  // count to surface. Prevents an empty section for graph-first exec summaries.
  const hasVectorInfo = vectorRaw != null || audit.length > 0;
  const showRetrievalGate =
    hasVectorInfo || rankedCount != null || embedCacheHit != null || hydeCacheHit != null;

  return (
    <details className="rag-debug" open>
      <summary>
        RAG Debug &middot; {pipelineLabel} &middot;{" "}
        {strategyChip.label} &middot; {publicationsFound} pubs &middot; {finalModel}
        {hydeUsed ? (hydeCacheHit === true ? " • HyDE (cache)" : " • HyDE (generated)") : ""}
        {yearFilterActive ? ` • year ${yearFilter?.from ?? "…"}–${yearFilter?.to ?? "…"}` : ""}
        {totalMs != null ? ` • ctx ${Math.round(totalMs)}ms` : ""}
        {clientTfftMs != null ? ` • TFFT ${Math.round(clientTfftMs)}ms` : ""}
        {tokenCounts.total_input != null ? ` • ~${tokenCounts.total_input} tok in` : ""}
      </summary>

      <div className="rag-debug-sections">
        {/* Status strip: always visible, no expand needed. One pill per signal. */}
        <div className="rag-debug-status">
          <span className={strategyChip.cls}>{strategyChip.label}</span>
          <span className={hydeChip.cls} title={hydeChip.title}>{hydeChip.label}</span>
          {yearFilterChip && (
            <span className={yearFilterChip.cls}>{yearFilterChip.label}</span>
          )}
          {language && (
            <span className="rag-debug-chip rag-debug-chip-muted">lang {language}</span>
          )}
          {embedCacheHit != null && (
            <span
              className={embedCacheHit
                ? "rag-debug-chip rag-debug-chip-kept"
                : "rag-debug-chip rag-debug-chip-muted"}
              title="Embedding cache: HIT means Ollama embed was skipped."
            >
              embed {embedCacheHit ? "HIT" : "miss"}
            </span>
          )}
        </div>

        {Object.keys(timings).length > 0 && (
          <details open>
            <summary>
              Timings{totalMs != null ? ` — ${Math.round(totalMs)}ms total` : ""}
            </summary>
            <dl className="rag-debug-kv">
              {Object.entries(timings)
                .filter(([k]) => k !== "context_build_total_ms")
                .sort(([, a], [, b]) => b - a)
                .map(([k, v]) => (
                  <Fragment key={k}>
                    <dt>{timingLabel(k)}</dt>
                    <dd>{fmtMs(v)}</dd>
                  </Fragment>
                ))}
            </dl>
          </details>
        )}

        {showRetrievalGate && (
          <details open>
            <summary>
              Retrieval gate
              {vectorRaw != null ? ` — ${vectorKept ?? 0}/${vectorRaw} kept` : ""}
              {rankedCount != null ? ` — ${rankedCount} ranked entries` : ""}
            </summary>
            <dl className="rag-debug-kv">
              {hydeCacheHit != null && (
                <>
                  <dt>HyDE cache</dt>
                  <dd>
                    <span className={chipClass(hydeCacheHit ? "kept" : "dropped_cap")}>
                      {hydeCacheHit ? "HIT" : "miss"}
                    </span>
                  </dd>
                </>
              )}
              {embedCacheHit != null && (
                <>
                  <dt>embed cache</dt>
                  <dd>
                    <span className={chipClass(embedCacheHit ? "kept" : "dropped_cap")}>
                      {embedCacheHit ? "HIT" : "miss"}
                    </span>
                  </dd>
                </>
              )}
              {hasVectorInfo && (
                <>
                  <dt>raw / kept</dt>
                  <dd>
                    {vectorRaw ?? 0} → {vectorKept ?? 0}
                  </dd>
                  <dt>score threshold</dt>
                  <dd>{vectorThreshold != null ? vectorThreshold.toFixed(2) : "—"}</dd>
                  <dt>score min / mean / max</dt>
                  <dd>
                    {fmtScore(scoreStats.min)} / {fmtScore(scoreStats.mean)} /{" "}
                    {fmtScore(scoreStats.max)}
                  </dd>
                </>
              )}
              {rankedCount != null && (
                <>
                  <dt>ranked entries</dt>
                  <dd>{rankedCount}</dd>
                </>
              )}
            </dl>

            {audit.length > 0 && (
              <details>
                <summary>Per-row verdict ({audit.length})</summary>
                <div className="rag-debug-scroll">
                  <table className="rag-debug-audit">
                    <tbody>
                      {audit.map((row, i) => (
                        <tr key={row.doi ?? i}>
                          <td>
                            <span className={chipClass(row.status)}>{row.status ?? "?"}</span>
                          </td>
                          <td><code>{fmtScore(row.score)}</code></td>
                          <td>{row.year ?? "?"}</td>
                          <td className="rag-debug-title" title={row.title ?? row.doi ?? ""}>
                            {row.title ?? row.doi ?? "(untitled)"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </details>
        )}

        {tokenCounts.total_input != null && (
          <details>
            <summary>
              Token budget — {tokenCounts.total_input}/{tokenCounts.context_window} in
              {pubsStripped != null && pubsStripped > 0
                ? ` • ${pubsStripped} pubs stripped to fit`
                : ""}
            </summary>
            <dl className="rag-debug-kv">
              <dt>system prompt</dt>
              <dd>{tokenCounts.system_prompt} tok</dd>
              <dt>user prompt</dt>
              <dd>{tokenCounts.user_prompt} tok</dd>
              <dt>total input</dt>
              <dd>{tokenCounts.total_input} tok</dd>
              <dt>reply budget</dt>
              <dd>{tokenCounts.reply_budget} tok</dd>
              <dt>context window</dt>
              <dd>{tokenCounts.context_window} tok</dd>
            </dl>
          </details>
        )}

        <details>
          <summary>Models per stage</summary>
          <dl className="rag-debug-kv">
            <dt>final answer</dt>
            <dd>{models.final_answer ?? "—"}</dd>
            <dt>HyDE</dt>
            <dd>{models.hyde ?? "not used"}</dd>
            <dt>embedding</dt>
            <dd>{models.embedding ?? "not used"}</dd>
          </dl>
        </details>

        {hydeUsed && (
          <details>
            <summary>HyDE hypothetical document</summary>
            <pre className="rag-debug-scroll">{(info.hyde_text as string) ?? "(not captured)"}</pre>
          </details>
        )}

        <details>
          <summary>Retrieved publications ({publicationsFound})</summary>
          <div className="rag-debug-scroll">
            {publications.map((pub, i) => (
              <details key={pub.doi ?? i} className="rag-debug-pub">
                <summary>
                  {pub.title ?? "Untitled"} ({pub.year ?? "?"})
                  {pub.score != null ? ` — score ${pub.score.toFixed(3)}` : ""}
                  {pub.abstract_present === false ? " — no abstract" : ""}
                </summary>
                <pre>{JSON.stringify(pub, null, 2)}</pre>
              </details>
            ))}
          </div>
        </details>

        <details>
          <summary>User prompt</summary>
          <pre>{(info.user_prompt as string) ?? ""}</pre>
        </details>

        <details>
          <summary>System prompt ({((info.system_prompt as string) ?? "").length} chars)</summary>
          <pre className="rag-debug-scroll">{(info.system_prompt as string) ?? ""}</pre>
        </details>

        <details>
          <summary>Entity / filter / counts</summary>
          <pre>
            {JSON.stringify(
              {
                entity: info.entity,
                year_filter: info.year_filter,
                graph_pub_count: info.graph_pub_count,
                graph_first_threshold: info.graph_first_threshold,
                ranked_list_count: info.ranked_list_count,
              },
              null,
              2,
            )}
          </pre>
        </details>

        <details>
          <summary>LLM options</summary>
          <pre>{JSON.stringify(info.llm_opts, null, 2)}</pre>
        </details>
      </div>
    </details>
  );
};

export default DebugPanel;
