// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { useBreadcrumb, truncateBreadcrumb } from "../../hooks/useBreadcrumb";
import type { EntityRef } from "../../types/types";
import { IconPerson, IconOrganization, IconHome } from "../../assets/icons";
import "./BreadcrumbTrail.css";

interface BreadcrumbTrailProps {
  /** The entity currently being viewed — always shown as the last crumb. */
  currentEntity?: EntityRef | null;
}

function EntityTypeIcon({ type }: { type: EntityRef["type"] }) {
  return type === "person"
    ? <IconPerson className="breadcrumb-icon" />
    : <IconOrganization className="breadcrumb-icon" />;
}

/**
 * SPA breadcrumb trail synced with the custom history-backed breadcrumb store.
 * Always starts with a "Home" crumb that links back to /.
 */
const BreadcrumbTrail = ({ currentEntity }: BreadcrumbTrailProps) => {
  const { t } = useTranslation();
  const trail = useBreadcrumb();
  const trailRef = useRef<HTMLElement>(null);

  // Build the display trail: history items + current entity (if not already last).
  const historyItems = currentEntity
    ? trail.filter((e) => !(e.id === currentEntity.id && e.type === currentEntity.type))
    : trail.slice(0, -1);

  // A Home crumb is always rendered, so we no longer hide the trail when history is empty.

  const handleNavigate = (index: number, e: React.MouseEvent) => {
    const isModifiedClick = e.ctrlKey || e.metaKey || e.button === 1;
    // Only handle the navigation if the link is opened in this tab (and not some other using ctrl click)
    if (!isModifiedClick) {
      const target = historyItems[index];
      // The store trail may include the current entity at the end — find the
      // matching store index so truncation works correctly.
      const storeIndex = trail.findIndex(
        (item) => item.id === target.id && item.type === target.type,
      );
      if (storeIndex >= 0) truncateBreadcrumb(storeIndex);
    }
  };

  useEffect(() => {
    const el = trailRef.current;
    if (!el) return;
    el.scrollTo({ left: el.scrollWidth, behavior: "smooth" });
  }, [trail, currentEntity]);

  return (
    <nav ref={trailRef} className="breadcrumb-trail" aria-label="breadcrumb">
      <ol className="breadcrumb-list">
        <li className="breadcrumb-item">
          <Link className="breadcrumb-link" to="/">
            <IconHome className="breadcrumb-icon" />
            {t("breadcrumb.home")}
          </Link>
          {(historyItems.length > 0 || currentEntity) && (
            <span className="breadcrumb-separator" aria-hidden>&gt;</span>
          )}
        </li>
        {historyItems.map((item, index) => (
          <li key={`${item.type}:${item.id}`} className="breadcrumb-item">
            <Link
              className="breadcrumb-link"
              to={`/${item.type}/${item.id}`}
              onClick={(e) => handleNavigate(index, e)}
            >
              <EntityTypeIcon type={item.type} />
              {item.label}
            </Link>
            <span className="breadcrumb-separator" aria-hidden>&gt;</span>
          </li>
        ))}
        {currentEntity && (
          <li className="breadcrumb-item">
            <span className="breadcrumb-current" aria-current="page">
              <EntityTypeIcon type={currentEntity.type} />
              {currentEntity.label}
            </span>
          </li>
        )}
      </ol>
    </nav>
  );
};

export default BreadcrumbTrail;
