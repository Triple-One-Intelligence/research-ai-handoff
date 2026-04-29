// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

/** Utility helpers for right-panel publication year filter inputs. */

/**
 * Parses a year input field value into a number.
 * @returns `undefined` for empty/invalid input so callers can treat it as "no bound".
 */
export function parseYearInput(raw: string): number | undefined {
  const t = raw.trim();
  if (!t) return undefined;
  const n = Number.parseInt(t, 10);
  return Number.isFinite(n) ? n : undefined;
}

/**
 * Parses year filter input only when it looks complete enough for backend filtering.
 * Partial values (for example `20`) are ignored to avoid premature filtering.
 */
export function parsePublicationFilterYearInput(raw: string): number | undefined {
  const t = raw.trim();
  if (!t) return undefined;
  if (!/^\d{4,}$/.test(t)) return undefined;
  return parseYearInput(t);
}

/**
 * Normalizes a year text input to an accepted range before submitting filters.
 * @param maxYear Inclusive upper bound, usually the current year.
 */
export function clampPublicationYearInput(raw: string, maxYear: number): string {
  if (raw.trim() === '') return '';
  const parsed = parseYearInput(raw);
  if (parsed == null) return raw;
  return String(Math.min(Math.max(parsed, 0), maxYear));
}
