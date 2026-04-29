// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import toast from 'react-hot-toast';
import axios from 'axios';
import i18n from './i18n';

// Displays a translated toast for Axios errors based on HTTP status code.
// 400 errors are skipped — these are validation issues handled client-side.
/**
 * Shows a localized toast for transport/server failures.
 *
 * Validation-style 400 errors are intentionally ignored because those are shown
 * inline by form/page logic instead of global toasts.
 */
export function showErrorToast(error: unknown): void {
  if (axios.isAxiosError(error)) {
    // Skip 400 errors
    if (error.response?.status === 400) return;

    // No response means the server was unreachable (network error).
    if (!error.response) {
      toast.error(i18n.t('errors.networkError'));
      return;
    }

    const status = error.response.status;
    if (status === 503) toast.error(i18n.t('errors.serviceUnavailable'), { id: 'err-503' });       // Service temporarily down
    else if (status === 502) toast.error(i18n.t('errors.aiServiceError'), { id: 'err-502' });      // AI service proxy error
    else toast.error(i18n.t('errors.serverError'), { id: 'err-server' });                          // 500 or other server error
    return;
  }

  toast.error(i18n.t('errors.unknown'));
}
