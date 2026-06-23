// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from "react-i18next";
import type { EntityType } from "../../../types/types";

interface EntityHeaderProps {
  entityType: EntityType;
  entityLabel: string;
}

function EntityHeader({ entityType, entityLabel }: EntityHeaderProps) {
  const { t } = useTranslation();
  const entityTypeLabel =
    entityType === "organization"
      ? t("rightPanel.entityTypeOrganization")
      : t("rightPanel.entityTypePerson");

  return (
    <div className="right-panel-sticky-top">
      <div className="right-panel-entity-header">
        <span
          className={`entity-type-pill ${entityType === "organization" ? "entity-type-pill--organization" : "entity-type-pill--person"}`}
        >
          {entityTypeLabel}
        </span>
        <h2 className="right-panel-entity-name">{entityLabel}</h2>
        <p className="right-panel-subtitle">{t("rightPanel.connectionsOverview")}</p>
      </div>
    </div>
  );
}

export default EntityHeader;
