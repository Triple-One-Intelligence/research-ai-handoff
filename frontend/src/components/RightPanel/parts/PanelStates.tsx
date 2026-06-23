// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from "react-i18next";
import { ConnectionListSkeleton } from "./ConnectionListSkeleton";

export function PlaceholderPanel() {
  const { t } = useTranslation();
  return (
    <aside className="right-panel">
      <div className="placeholder-panel">
        <p>{t("rightPanel.selectEntity")}</p>
      </div>
    </aside>
  );
}

export function LoadingSkeleton() {
  const { t } = useTranslation();
  return (
    <aside
      className="right-panel"
      aria-busy="true"
      aria-label={t("rightPanel.loadingConnections")}
    >
      <ConnectionListSkeleton variant="person" rows={4} />
    </aside>
  );
}

interface ErrorPanelProps {
  message: string | null;
  onRetry: () => void;
}

export function ErrorPanel({ message, onRetry }: ErrorPanelProps) {
  const { t } = useTranslation();
  return (
    <aside className="right-panel">
      <div className="right-panel-error">
        <p>{t("rightPanel.loadFailed")}</p>
        {message ? (
          <p className="right-panel-error-detail">{message}</p>
        ) : null}
        <button
          type="button"
          className="btn btn--sm"
          onClick={onRetry}
        >
          {t("rightPanel.retry")}
        </button>
      </div>
    </aside>
  );
}
