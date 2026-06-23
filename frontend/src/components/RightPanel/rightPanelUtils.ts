// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import axios from "axios";
import type {
  PrefetchSlots,
  SectionKey,
  SectionState,
} from "../../types/types";
import { parseFastApiDetail } from "../../toast";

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

export const createInitialPagination = (): Record<SectionKey, SectionState> => ({
  people: { nextCursor: null, hasMore: false, loading: false },
  publications: { nextCursor: null, hasMore: false, loading: false },
  organizations: { nextCursor: null, hasMore: false, loading: false },
});

export const emptyPrefetchSlots = (): PrefetchSlots => ({
  people: null,
  publications: null,
  organizations: null,
});

export const getEntityKey = (entity: { id: string; type: string }) =>
  `${entity.type}:${entity.id}`;

/**
 * Derives a concise message for inline UI from Axios errors (prefers FastAPI `detail`).
 */
export const getErrorMessage = (error: unknown): string | null => {
  if (axios.isAxiosError(error)) {
    const detail = parseFastApiDetail(error.response?.data);
    if (detail) {
      return detail;
    }
    if (error.message) {
      return error.message;
    }
    return null;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return null;
};
