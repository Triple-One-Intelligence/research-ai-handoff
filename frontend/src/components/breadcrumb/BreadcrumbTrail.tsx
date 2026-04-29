// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useNavigate } from "react-router";
import { useBreadcrumb, truncateBreadcrumb } from "../../hooks/useBreadcrumb";
import type { EntityRef } from "../../types/types";
import "./BreadcrumbTrail.css";

interface BreadcrumbTrailProps {
  /** The entity currently being viewed — always shown as the last crumb. */
  currentEntity?: EntityRef | null;
}

/**
 * SPA breadcrumb trail synced with the custom history-backed breadcrumb store.
 */
const BreadcrumbTrail = ({ currentEntity }: BreadcrumbTrailProps) => {
  const trail = useBreadcrumb();
  const navigate = useNavigate();

  // Build the display trail: history items + current entity (if not already last).
  const historyItems = currentEntity
    ? trail.filter((e) => !(e.id === currentEntity.id && e.type === currentEntity.type))
    : trail.slice(0, -1);

  // Nothing to show if there's no history and no current entity.
  if (historyItems.length === 0 && !currentEntity) return null;

  const handleNavigate = (index: number) => {
    const target = historyItems[index];
    // The store trail may include the current entity at the end — find the
    // matching store index so truncation works correctly.
    const storeIndex = trail.findIndex(
      (e) => e.id === target.id && e.type === target.type,
    );
    if (storeIndex >= 0) truncateBreadcrumb(storeIndex);
    navigate(`/${target.type}/${target.id}`);
  };

  return (
    <nav className="breadcrumb-trail" aria-label="breadcrumb">
      <span className="breadcrumb-divider" aria-hidden>/</span>
      <ol className="breadcrumb-list">
        {historyItems.map((item, index) => (
          <li key={`${item.type}:${item.id}`} className="breadcrumb-item">
            <button
              className="breadcrumb-link"
              onClick={() => handleNavigate(index)}
            >
              {item.label}
            </button>
            <span className="breadcrumb-separator" aria-hidden>/</span>
          </li>
        ))}
        {currentEntity && (
          <li className="breadcrumb-item">
            <span className="breadcrumb-current" aria-current="page">
              {currentEntity.label}
            </span>
          </li>
        )}
      </ol>
    </nav>
  );
};

export default BreadcrumbTrail;
