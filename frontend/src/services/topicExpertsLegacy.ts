// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { BackendSource, Turn } from "../hooks/useStreamingResponse";
import type { EntityRef } from "../types/types";

/** Old IndexedDB shape: table payload from ``topic_experts`` SSE before Markdown streaming. */
type LegacyEvidence = { doi?: string; title?: string | null };
type LegacyExpert = { author_id?: string; name?: string; evidence?: LegacyEvidence[] };
type LegacyTopicExpertsPayload = {
  keyword?: string;
  experts?: LegacyExpert[];
};

/**
 * Escape Markdown inline characters (`\`, `*`, `_`, `[`, `]`, `` ` ``) in
 * `value` so the string renders as literal text when embedded inside bold,
 * list, or link constructs.
 */
function escapeMarkdownInline(value: string): string {
  let out = "";
  for (const ch of value) {
    if ("\\*_[]`".includes(ch)) out += `\\${ch}`;
    else out += ch;
  }
  return out;
}

/**
 * Rebuild Markdown prose, sources, and entity mentions from a legacy cached
 * `topicExperts` payload.
 *
 * The old format stored a structured JSON object (keyword + experts list)
 * instead of a pre-rendered Markdown string. This function reconstructs the
 * same Markdown the current SSE pipeline emits so history renders correctly.
 * Language-aware strings (NL/EN) are selected from `language`.
 *
 * @param payload - Legacy `topicExperts` object from an old IndexedDB record.
 * @param language - Normalized BCP-47 tag used to select NL vs EN strings.
 * @returns `{ text, sources, entityMentions }` matching the current `Turn` shape.
 */
function proseFromLegacyPayload(
  payload: LegacyTopicExpertsPayload,
  language: string,
): { text: string; sources: BackendSource[]; entityMentions: EntityRef[] } {
  const lang = (language || "en").toLowerCase();
  const isNl = lang.startsWith("nl");
  const untitled = isNl ? "(Publicatie zonder titel)" : "(Untitled publication)";
  const experts = Array.isArray(payload.experts) ? payload.experts : [];
  const keyword = (payload.keyword ?? "").trim();

  if (experts.length === 0) {
    const emptyMsg = isNl
      ? "Er zijn voor dit onderwerp geen passende publicaties gevonden bij leden van de organisatie."
      : "No matching publications were found for this topic among members of the organisation.";
    return { text: `${emptyMsg}\n`, sources: [], entityMentions: [] };
  }

  const doiToN = new Map<string, number>();
  const sources: BackendSource[] = [];
  const entityMentions: EntityRef[] = [];
  const seenPerson = new Set<string>();

  for (const ex of experts) {
    const aid = (ex.author_id ?? "").trim();
    const name = (ex.name ?? "").trim() || aid;
    if (aid && !seenPerson.has(aid)) {
      seenPerson.add(aid);
      entityMentions.push({ id: aid, type: "person", label: name });
    }
    for (const ev of ex.evidence ?? []) {
      const doi = (ev.doi ?? "").trim();
      if (!doi || doiToN.has(doi)) continue;
      const n = doiToN.size + 1;
      doiToN.set(doi, n);
      const rawTitle = (ev.title ?? "").trim();
      const title = rawTitle || untitled;
      sources.push({ n, title, doi, year: null });
    }
  }

  const kwEsc = escapeMarkdownInline(keyword || "—");
  const intro = isNl
    ? `Personen met de publicaties die het beste aansluiten bij het onderwerp **${kwEsc}** (op basis van semantische match):\n\n`
    : `People whose publications best match the topic **${kwEsc}** (by semantic similarity):\n\n`;

  const lines: string[] = [intro];
  for (const ex of experts) {
    const name = (ex.name ?? "").trim() || (ex.author_id ?? "").trim();
    const nameEsc = escapeMarkdownInline(name);
    const parts: string[] = [];
    for (const ev of ex.evidence ?? []) {
      const doi = (ev.doi ?? "").trim();
      if (!doi) continue;
      const n = doiToN.get(doi);
      if (n === undefined) continue;
      const rawTitle = (ev.title ?? "").trim();
      const titleDisp = escapeMarkdownInline(rawTitle || untitled);
      parts.push(`${titleDisp} [${n}]`);
    }
    if (parts.length === 0) continue;
    lines.push(`- **${nameEsc}**`);
    for (const p of parts) {
      lines.push(`  - ${p}`);
    }
  }

  const text = `${lines.join("\n").trim()}\n`;
  return { text, sources, entityMentions };
}

/**
 * Expands legacy ``topicExperts`` cache rows into Markdown + sources so history matches the
 * current SSE contract.
 */
export function migrateLegacyTopicExpertTurn(turn: Turn, language: string): Turn {
  const legacy = (turn as Turn & { topicExperts?: LegacyTopicExpertsPayload | null }).topicExperts;
  if (!legacy || typeof legacy !== "object") return turn;
  if (turn.text.trim().length > 0) return turn;

  const { text, sources, entityMentions } = proseFromLegacyPayload(legacy, language);
  const next: Turn = {
    ...turn,
    text,
    sources: sources.length > 0 ? sources : null,
    entityMentions: entityMentions.length > 0 ? entityMentions : null,
  };
  delete (next as Record<string, unknown>).topicExperts;
  return next;
}
