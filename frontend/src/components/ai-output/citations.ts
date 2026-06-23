// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

export interface SourceRef {
  n: number;
  title: string;
  url?: string;
  doi?: string;
}

export interface ParsedAnswer {
  prose: string;
  sources: SourceRef[];
}

const SOURCES_HEADING = /(?:^|\n)\s*(?:#{1,6}\s*)?\*{0,2}\s*(?:Sources|Bronnen|References|Referenties)\s*\*{0,2}\s*\n/i;

const URL_RE = /https?:\/\/[^\s)]+/i;
const DOI_RE = /\b10\.\d{4,9}\/[^\s)]+/i;

/**
 * Extract the first URL or bare DOI from a source title string.
 * DOIs found inside a `doi.org/` URL are returned as both `url` and `doi`.
 */
function extractUrlAndDoi(title: string): { url?: string; doi?: string } {
  const urlMatch = title.match(URL_RE)?.[0]?.replace(/[.,;]+$/, "");
  if (urlMatch) {
    const doiFromUrl = urlMatch.match(/doi\.org\/(.+)/i)?.[1];
    return { url: urlMatch, doi: doiFromUrl };
  }
  const doiMatch = title.match(DOI_RE)?.[0]?.replace(/[.,;]+$/, "");
  if (doiMatch) {
    return { url: `https://doi.org/${doiMatch}`, doi: doiMatch };
  }
  return {};
}
/**
 * Removes HTML the model sometimes emits inside publication titles (e.g.
 * `<sup>*</sup>` for a star note) so the references list shows plain text
 * instead of raw angle-bracket markup.
 */
export function sanitizeSourceTitleForDisplay(title: string): string {
  return title
    .replace(/<[^>]+>/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Parse the body of a `**Sources**` block into structured SourceRef objects.
 * Accepts both `[N] Title` and `- [N] Title` line formats.
 */
function parseSourceLines(block: string): SourceRef[] {
  const out: SourceRef[] = [];
  const lineRe = /^\s*[-*]?\s*\[(\d+)\]\s*(.+?)\s*$/;
  for (const raw of block.split("\n")) {
    const m = raw.match(lineRe);
    if (!m) continue;
    const n = parseInt(m[1], 10);
    const title = sanitizeSourceTitleForDisplay(m[2].trim());
    if (!title) continue;
    const { url, doi } = extractUrlAndDoi(title);
    out.push({ n, title, url, doi });
  }
  return out;
}

/**
 * Split LLM output into prose and a structured sources list.
 *
 * Looks for a `**Sources**` / `**Bronnen**` heading and parses the numbered
 * list below it. Returns the original text unchanged when no heading or no
 * parseable entries are found.
 *
 * @param text - Raw LLM output (markdown).
 * @returns `{ prose, sources }` — prose is the text before the sources heading;
 *   sources is empty when no valid block was found.
 */
export function extractSources(text: string): ParsedAnswer {
  const match = text.match(SOURCES_HEADING);
  if (!match || match.index === undefined) return { prose: text, sources: [] };
  const start = match.index + (match[0].startsWith("\n") ? 1 : 0);
  const headingEnd = match.index + match[0].length;
  const tail = text.slice(headingEnd);
  const sources = parseSourceLines(tail);
  if (sources.length === 0) return { prose: text, sources: [] };
  const prose = text.slice(0, start).replace(/\s+$/, "");
  return { prose, sources };
}

/**
 * Matches citation fragments in multiple model-output styles:
 * 1) `(Source: [1][3])`
 * 2) `[1][3]`
 * 3) `[1, 3, 5]`
 * 4) A bare trailing number like `... 2` (seen in some model outputs)
 * 
 * The bracketed bare form still requires a non-word char behind it so we
 * don't hijack markdown link targets like `[click here]`, and disallows
 * `(` or `[` ahead so we don't touch inline link syntax `[1](url)` or chained
 * `[1][2]` groups (those are already covered by the `+` quantifier).
 *
 * We deliberately do NOT block a trailing `:` even though that could in
 * theory clash with markdown reference-link definitions (`[1]: https://…`),
 * because CommonMark only treats `[N]:` as a ref-link definition at the
 * START of a line. The LLM frequently emits `**Title** [1]: explanation`
 * inside list items, which is just a citation followed by a colon — blocking
 * all `[N]:` citations would leak hallucinated-shaped output everywhere and
 * leave the references box empty.
 *
 * The bare-number alternative uses lookbehinds (instead of `^|[\s(]`) so it
 * only fires after a real word/punctuation char followed by a space-or-tab,
 * or directly after `(`. This deliberately excludes line-leading digits like
 * `\n2.` or `\n  3.`, which are markdown ordered-list markers — turning those
 * into citation links breaks the list rendering and collapses every item
 * onto a single paragraph with no line breaks (e.g. the "Top 5 topics" view).
 *
 * The trailing `\.(?!\d)` (instead of plain `.`) ensures we never linkify a
 * digit that is followed by another digit through a period — that pattern
 * is the canonical DOI / version-number / IP-address shape (`10.1088`,
 * `1.2.3`, `192.168`). DOI and URL spans are also masked out before this
 * regex runs (see `maskNonCitationSpans`), so this is defence-in-depth.
 */
const INLINE_GROUP =
  /(?:\(Source:\s*((?:\[\d+\])+|\[\d+(?:\s*,\s*\d+)+\])\s*\))|(?<![\w\\])((?:\[\d+\])+|\[\d+(?:\s*,\s*\d+)+\])(?![([])|(?:(?<=\S[ \t])|(?<=\())(\d{1,4})(?=(?:[,;:!?)]|\.(?!\d)|\s*$))/gim;

/**
 * Drops a duplicate footnote the model sometimes emits immediately after a
 * bracket citation block, e.g. `[1, 2]<sup>2</sup>` — the superscript is
 * already covered by the parsed citation links. Only spaces/tabs are allowed
 * between `]` and `<sup>` so we never swallow newlines (which would glue
 * separate markdown lines, e.g. top-5 topics, into one paragraph).
 */
function stripRedundantSupAfterCitationBracket(text: string): string {
  return text.replace(/\][ \t]*<sup>[ \t]*\d+[ \t]*<\/sup>/gi, "]");
}
/** 
 * Brackets whose first non-space token is one of these labels are NEVER
 * citations — they enclose a literal identifier or reference (e.g.
 * `[DOI: 10.1088/...]`, `[arXiv:2104.03179]`, `[Fig. 2]`). Short-circuiting
 * here keeps the bare-number scan inside `linkifyCitations` from ever
 * peeking at the digits inside such a bracket.
 */
const NON_CITATION_BRACKET_LABEL =
  /^\s*(?:doi|arxiv|isbn|issn|orcid|url|fig\.?|figure|eq\.?|equation|ref\.?|table|chap\.?|chapter|sec\.?|section|p\.?|pp\.?|page|pages)\b[^\]]*$/i;


/**
 * Rewrite bracket groups like `[2,<sup>7, 8</sup>, 9]` into plain `[2, 7, 8, 9]`.
 *
 * Inline HTML tags inside bracket groups break `INLINE_GROUP`, so only inner
 * fragments match and the UI shows inconsistent superscript styling. This
 * pre-pass strips common inline tags and normalizes comma-separated all-digit
 * groups. Non-citation brackets (DOIs, arXiv ids, figure refs, etc.) are left
 * untouched via the `NON_CITATION_BRACKET_LABEL` guard.
 */
function normalizeMalformedCitationBrackets(text: string): string {
  return text.replace(/\[[^\]\n]{0,800}\]/g, (whole) => {
    const inner = whole.slice(1, -1);
    if (!/\d/.test(inner)) return whole;
    // Bracketed identifiers like `[DOI: 10.1088/...]` or `[arXiv:2104.03179]`
    // contain digits but are NOT citations; bail out early so we never even
    // consider rewriting them.
    if (NON_CITATION_BRACKET_LABEL.test(inner)) return whole;
    const hadTags = /<[^>]+>/.test(inner);
    const withoutTags = inner.replace(/<\/?(?:sup|sub|small|span|b|i|em|strong)\b[^>]*>/gi, "");
    const parts = withoutTags
      .split(",")
      .map((p) => p.trim())
      .filter((p) => p.length > 0);
    if (parts.length === 0 || !parts.every((p) => /^\d+$/.test(p))) return whole;
    const normalizedBody = parts.join(", ");
    const innerCompact = inner.replace(/\s/g, "");
    const normalizedCompact = normalizedBody.replace(/\s/g, "");
    if (!hadTags && innerCompact === normalizedCompact) return whole;
    return `[${normalizedBody}]`;
  });
}
/**
 * Sentinel characters used when masking spans that must be invisible to the
 * citation regex. ASCII control chars never appear in normal LLM prose or
 * markdown, so we can safely round-trip through them. Each masked span is
 * replaced with `\u0001<index>\u0002` and restored verbatim afterwards.
 */
const MASK_OPEN = "\u0001";
const MASK_CLOSE = "\u0002";

/**
 * Spans that may contain digits but must never be parsed as citations:
 *   - DOIs (`10.1088/...`) — match the same shape as `DOI_RE` but globally.
 *   - URLs (`http(s)://...`) — including `https://doi.org/...` links.
 *   - Identifier brackets (`[DOI: ...]`, `[arXiv:...]`, etc.) — already
 *     short-circuited in `normalizeMalformedCitationBrackets`, but we mask
 *     them too so the bare-number alternative inside `INLINE_GROUP` cannot
 *     reach into them via `\S[ \t]` lookbehind across a colon.
 *   - Inline markdown links / images (`[label](url)` and `![alt](url)`) —
 *     numbers inside `url` would otherwise be vulnerable to the bare-number
 *     rule once `(` is allowed as a lookbehind.
 */
const DOI_GLOBAL_RE = /\b10\.\d{4,9}\/[^\s\])>]+/g;
const URL_GLOBAL_RE = /https?:\/\/[^\s\])>]+/gi;
const MD_LINK_GLOBAL_RE = /!?\[[^\]\n]*\]\([^)\n]*\)/g;
const IDENTIFIER_BRACKET_GLOBAL_RE = new RegExp(
  // Mirrors NON_CITATION_BRACKET_LABEL but anchored to a full bracket span.
  "\\[\\s*(?:doi|arxiv|isbn|issn|orcid|url|fig\\.?|figure|eq\\.?|equation|ref\\.?|table|chap\\.?|chapter|sec\\.?|section|p\\.?|pp\\.?|page|pages)\\b[^\\]\\n]{0,400}\\]",
  "gi",
);

interface MaskedText {
  text: string;
  spans: string[];
}

/**
 * Replace every DOI, URL, identifier-bracket, and markdown-link span with a
 * sentinel placeholder so the citation regex never inspects digits inside them.
 *
 * Overlapping ranges are merged before replacement. Each masked span is stored
 * in the returned `spans` array and can be restored verbatim by
 * `unmaskNonCitationSpans`.
 *
 * @param input - Prose text to mask.
 * @returns `{ text, spans }` — masked text and the original span strings.
 */
function maskNonCitationSpans(input: string): MaskedText {
  const spans: string[] = [];
  const ranges: Array<{ start: number; end: number }> = [];
  for (const re of [
    MD_LINK_GLOBAL_RE,
    IDENTIFIER_BRACKET_GLOBAL_RE,
    URL_GLOBAL_RE,
    DOI_GLOBAL_RE,
  ]) {
    re.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = re.exec(input)) !== null) {
      ranges.push({ start: match.index, end: match.index + match[0].length });
      // Defensive guard against zero-width matches that would loop forever.
      if (match[0].length === 0) re.lastIndex++;
    }
  }
  if (ranges.length === 0) return { text: input, spans };
  ranges.sort((a, b) => a.start - b.start || a.end - b.end);
  const merged: Array<{ start: number; end: number }> = [];
  for (const range of ranges) {
    const last = merged[merged.length - 1];
    if (last && range.start < last.end) {
      last.end = Math.max(last.end, range.end);
      continue;
    }
    merged.push({ start: range.start, end: range.end });
  }
  let out = "";
  let cursor = 0;
  for (const { start, end } of merged) {
    out += input.slice(cursor, start);
    spans.push(input.slice(start, end));
    out += `${MASK_OPEN}${spans.length - 1}${MASK_CLOSE}`;
    cursor = end;
  }
  out += input.slice(cursor);
  return { text: out, spans };
}

/**
 * Restore every `\u0001<index>\u0002` placeholder produced by `maskNonCitationSpans`
 * back to its original text.
 *
 * @param input - Masked text.
 * @param spans - Original span strings in insertion order.
 * @returns Text with all placeholders replaced by their original content.
 */
function unmaskNonCitationSpans(input: string, spans: string[]): string {
  if (spans.length === 0) return input;
  return input.replace(
    new RegExp(`${MASK_OPEN}(\\d+)${MASK_CLOSE}`, "g"),
    (_full, idx) => spans[parseInt(idx, 10)] ?? "",
  );
}

/** Extract all integer citation indices from any supported citation fragment. */
function parseCitationNumbers(group: string): number[] {
  const nums: number[] = [];
  for (const m of group.matchAll(/\d+/g)) {
    nums.push(parseInt(m[0], 10));
  }
  return nums;
}

/** 
 * Defensive heuristic used when no authoritative list of valid source numbers
 * is available yet (e.g. very early in the stream, before the backend's
 * `sources` frame has been processed). Bracketed numbers in this range are
 * almost certainly years that the LLM accidentally emitted as `[2024]` where
 * the prompt template asked for `*(2024)*`, so we leave them as plain text
 * rather than rendering them as broken citation links.
 */
const YEAR_LIKE_MIN = 1900;
const YEAR_LIKE_MAX = 2100;

/**
 * Decide whether a number should be treated as a citation index.
 *
 * When `validNumbers` is provided and non-empty it is authoritative — only
 * numbers present in the set are citations. Without it, the year-heuristic
 * (1900–2100) prevents accidental `[2024]`-style tags from becoming links.
 *
 * @param n - Candidate number.
 * @param validNumbers - Authoritative set of document indices from the backend.
 */
function isCitationNumber(n: number, validNumbers?: Set<number>): boolean {
  if (validNumbers && validNumbers.size > 0) return validNumbers.has(n);
  return n < YEAR_LIKE_MIN || n > YEAR_LIKE_MAX;
}

/** 
 * Wrap each cited number in a clickable markdown link that targets the
 * corresponding entry in the references box. Uses cite:// protocol so the
 * existing markdown link renderer can recognize it. The numbers seen here
 * are also collected so the caller can build a fallback references box
 * when the model failed to emit a `**Sources**` block.
 */
export interface LinkifyResult {
  text: string;
  citedNumbers: number[];
}

/**
 * Replace inline citation fragments with `cite://` markdown links and collect
 * the cited document indices.
 *
 * Pipeline:
 * 1. Strip redundant `<sup>` after bracket groups.
 * 2. Normalize malformed `[2,<sup>7</sup>]`-style brackets.
 * 3. Mask DOIs, URLs, identifier-brackets, and markdown links behind sentinels
 *    so the citation regex never fires on digits inside those spans.
 * 4. Run `INLINE_GROUP` over the masked text, filtering by `validNumbers`.
 * 5. Restore masked spans.
 *
 * Numbers outside `validNumbers` (when provided) are silently dropped from
 * mixed groups; purely hallucinated groups are removed entirely. Year-shaped
 * numbers (1900–2100) are preserved as plain text when no authoritative set
 * is available.
 *
 * @param prose - Raw prose from the LLM (before sources block extraction).
 * @param turnId - Used to build `cite://turnId/N` link targets.
 * @param validNumbers - Authoritative backend source indices; omit for early-stream fallback.
 * @returns Rewritten text and sorted array of cited document numbers.
 */
// Presentational HTML the model sometimes emits instead of markdown. ReactMarkdown
// renders raw tags as literal text ("<br>", "&amp;"), so they must be converted or
// stripped before rendering. Only known-presentational tags are touched; anything
// else (e.g. "x < y" comparisons) is left alone.
const PRESENTATIONAL_HTML_TAG =
  /<\/?(?:br|sup|sub|b|i|em|strong|u|p|div|span|small|ul|ol|li|h[1-6]|table|thead|tbody|tr|td|th|hr|font|center|code|pre)\b[^>]*\/?>/gi;

/**
 * Convert/strip model-emitted HTML so the markdown renderer never shows raw tags:
 * `<br>` becomes a newline, other presentational tags are stripped (content kept),
 * and common entities (`&amp;`, `&nbsp;`, …) are decoded. Entities are decoded
 * AFTER tag stripping so `&lt;div&gt;` stays visible as text instead of becoming
 * a strippable tag.
 */
export function sanitizeModelHtml(text: string): string {
  if (!text || (!text.includes("<") && !text.includes("&"))) return text;
  return text
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(PRESENTATIONAL_HTML_TAG, "")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&quot;/gi, '"')
    .replace(/&(?:#0?39|apos);/gi, "'")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">");
}

/**
 * Models occasionally cite prompt-section names instead of document numbers —
 * `[Researcher profile]`, `[summary]`, `[samenvatting]` — artifacts of the
 * context-section headers, not real citations. Any bracket group without a
 * digit is such an artifact: real citations are `[N]`, and identifier brackets
 * (`[DOI: …]`, `[arXiv:…]`) all contain digits. Markdown link labels are
 * protected by the `(?!\()` lookahead. Removed before citation parsing, with
 * a punctuation-spacing cleanup afterwards.
 */
const NON_NUMERIC_BRACKET_TAG = /\[[^\]\n\d]{1,60}\](?!\()/g;

function stripNonNumericBracketTags(text: string): string {
  return text
    .replace(NON_NUMERIC_BRACKET_TAG, "")
    .replace(/[ \t]+([.,;:!?])/g, "$1");
}

export function linkifyCitations(
  prose: string,
  turnId: string,
  validNumbers?: Set<number>,
): LinkifyResult {
  const cited = new Set<number>();
  const proseNormalized = normalizeMalformedCitationBrackets(
    stripRedundantSupAfterCitationBracket(
      stripNonNumericBracketTags(sanitizeModelHtml(prose)),
    ),
  );
  // Hide DOI / URL / identifier-bracket / markdown-link spans behind sentinels
  // so the citation regex never inspects digits that live inside them. The
  // original text is restored (`unmaskNonCitationSpans`) once the rewrite
  // is complete.
  const masked = maskNonCitationSpans(proseNormalized);
  const replaced = masked.text.replace(INLINE_GROUP, (_full, grpA: string | undefined, grpB: string | undefined, grpC: string | undefined) => {
    const group = grpA ?? grpB ?? grpC;
    if (!group) return _full;
    // Bare numeric citations (e.g. "... 2") are only trusted when we have an
    // authoritative backend source-number set. This avoids turning generic
    // sentence numbers into links in contexts where validNumbers is missing.
    if (grpC && (!validNumbers || validNumbers.size === 0)) return _full;
    const nums = parseCitationNumbers(group);
    if (nums.length === 0) return _full;
    // Filter the group to only the numbers that pass validation. This way a
    // mixed group like `[6, 9, 17, 23]` (where 17 and 23 are hallucinated)
    // renders only the real citations as superscript links instead of being
    // dumped to plain text in full.
    const validOnly = nums.filter((n) => isCitationNumber(n, validNumbers));
    if (validOnly.length === 0) {
      // No real citations remain. Preserve the bracket as plain text only
      // when every original number is year-shaped (1900-2100), so that the
      // `[2020]`-style year tags survive while pure-hallucinated groups like
      // `[17, 18, 23]` are dropped entirely.
      const allYearLike = nums.every((n) => n >= YEAR_LIKE_MIN && n <= YEAR_LIKE_MAX);
      return allYearLike ? _full : "";
    }
    for (const n of validOnly) cited.add(n);
    // Multiple citations: include the comma INSIDE each link's text so the
    // separator inherits the superscript styling and the last entry has no
    // trailing comma. Markdown link text is rendered verbatim.
    return validOnly
      .map((n, i) => {
        const label = i < validOnly.length - 1 ? `${n},` : `${n}`;
        return `[${label}](cite://${encodeURIComponent(turnId)}/${n})`;
      })
      .join("");
  });
  const text = unmaskNonCitationSpans(replaced, masked.spans);
  return { text, citedNumbers: [...cited].sort((a, b) => a - b) };
}

/**
 * Merge parsed `**Sources**` entries with inline-cited numbers into a
 * deduplicated, sorted reference list.
 *
 * Entries that appear in `citedNumbers` but not in `parsed` receive a
 * placeholder title via `fallbackTitle` so every citation link still has a
 * valid target even when the LLM omitted its sources block.
 *
 * @param parsed - Structured sources extracted from the LLM's sources block.
 * @param citedNumbers - Indices collected by `linkifyCitations`.
 * @param fallbackTitle - Produces a placeholder label for a number with no parsed entry.
 * @param validNumbers - When provided, phantom numbers outside this set are excluded.
 * @returns Sources sorted ascending by `n`, without duplicates.
 */
export function mergeSources(
  parsed: SourceRef[],
  citedNumbers: number[],
  fallbackTitle: (n: number) => string,
  validNumbers?: Set<number>,
): SourceRef[] {
  const byNumber = new Map<number, SourceRef>();
  for (const s of parsed) if (!byNumber.has(s.n)) byNumber.set(s.n, s);
  for (const n of citedNumbers) {
    if (validNumbers && validNumbers.size > 0 && !validNumbers.has(n)) continue;
    if (!byNumber.has(n)) byNumber.set(n, { n, title: fallbackTitle(n) });
  }
  return [...byNumber.values()].sort((a, b) => a.n - b.n);
}
