// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import toast from 'react-hot-toast';
import axios from 'axios';
import i18n from './i18n';

// --- FastAPI error body parsing -------------------------------------------------
// Normalizes `detail` from JSON responses: string, or Pydantic-style list of { loc, msg, type }.

/**
 * Extracts a short human-readable message from a FastAPI/Starlette error JSON body.
 */
export function parseFastApiDetail(data: unknown): string | undefined {
  if (data == null || typeof data !== 'object') {
    return undefined;
  }
  const raw = (data as Record<string, unknown>).detail;
  if (typeof raw === 'string') {
    return raw;
  }
  if (Array.isArray(raw)) {
    const parts: string[] = [];
    for (const item of raw.slice(0, 4)) {
      if (item != null && typeof item === 'object' && 'msg' in item) {
        const msg = (item as { msg?: unknown }).msg;
        if (typeof msg === 'string' && msg.length > 0) {
          parts.push(msg);
        }
      }
    }
    return parts.length > 0 ? parts.join(' ') : undefined;
  }
  return undefined;
}

// --- HTTP status to user-facing message (shared by axios toasts and fetch/SSE paths) ---

/**
 * Maps an HTTP status (and optional API `detail`) to a localized message for toasts.
 */
export function messageForHttpStatus(status: number, detail?: string | null): string {
  const d = detail?.trim();
  const suffix = d && d.length > 0 && d.length < 200 ? `: ${d}` : '';

  if (status === 503) {
    return i18n.t('errors.serviceUnavailable') + suffix;
  }
  if (status === 502) {
    return i18n.t('errors.aiServiceError') + suffix;
  }
  if (status === 404) {
    return i18n.t('errors.notFound') + suffix;
  }
  if (status === 401) {
    return i18n.t('errors.unauthorized') + suffix;
  }
  if (status === 403) {
    return i18n.t('errors.forbidden') + suffix;
  }
  if (status === 409) {
    return i18n.t('errors.conflict') + suffix;
  }
  if (status === 422) {
    return i18n.t('errors.validationError') + suffix;
  }
  if (status === 429) {
    return i18n.t('errors.tooManyRequests') + suffix;
  }
  if (status >= 500) {
    return i18n.t('errors.serverError') + suffix;
  }
  if (status >= 400) {
    return i18n.t('errors.clientError') + suffix;
  }
  return i18n.t('errors.unknown');
}

// --- Axios global error toast ---------------------------------------------------

/**
 * Shows a localized toast for Axios errors based on HTTP status and FastAPI `detail`.
 *
 * Per-request `skipErrorToast: true` skips the toast (used when the caller shows inline UI).
 *
 * 400 responses are skipped: validation issues are usually surfaced next to the control;
 * autocomplete uses short queries that would otherwise spam toasts.
 */
export function showErrorToast(error: unknown): void {
  if (axios.isAxiosError(error)) {
    if (error.config?.skipErrorToast === true) {
      return;
    }

    if (error.response?.status === 400) {
      return;
    }

    if (!error.response) {
      toast.error(i18n.t('errors.networkError'));
      return;
    }

    const status = error.response.status;
    const detail = parseFastApiDetail(error.response.data);
    const msg = messageForHttpStatus(status, detail);
    toast.error(msg, { id: `err-${status}` });
    return;
  }

  toast.error(i18n.t('errors.unknown'));
}
