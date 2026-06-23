// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState } from "react";
import { useTranslation } from "react-i18next";
import type {
  ConnectionsResponse,
  PublicationVersion,
} from "../../../types/types";
import { fetchPublicationDetails } from "../../../api";
import ExpandableTruncatedText from "../../common/ExpandableTruncatedText";
import DoiRow from "./DoiRow";
import PublicationDetailModal from "../../publicationPopUp/PublicationDetailModal";
import { IconPublication, IconChevronRight } from "../../../assets/icons";

function PublicationItem({
  pub,
}: {
  pub: ConnectionsResponse["publications"][number];
}) {
  const { t } = useTranslation();
  const [showDetails, setShowDetails] = useState(false);
  const versions = pub.versions;
  const hasVersions = versions != null && versions.length > 1;
  const publicationTitle = pub.title ?? pub.doi;

  return (
    <li
      className="connection-item publication clickable"
      onClick={() => setShowDetails(true)}
      onMouseEnter={() => fetchPublicationDetails(pub.doi)}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          setShowDetails(true);
        }
      }}
      aria-label={t("publication.viewDetails", { title: publicationTitle })}
    >
      <span className="entity-type-badge publication" aria-hidden>
        <IconPublication />
      </span>
      <div className="publication-info">
        <ExpandableTruncatedText
          className="publication-title"
          text={publicationTitle}
          lines={2}
          expandLabel={t("rightPanel.showFullName")}
          collapseLabel={t("rightPanel.hideFullName")}
        />
        <span className="publication-meta">
          {[pub.year, pub.category].filter(Boolean).join(" · ")}
        </span>
        {hasVersions ? (
          <details className="versions-card">
            <summary
              className="btn btn--xs btn--disclosure btn--block versions-card-header"
              onClick={(e) => e.stopPropagation()}
              onKeyDown={(e) => e.stopPropagation()}
            >
              <span>
                {t("rightPanel.versions", { count: versions.length })}
              </span>
              <IconChevronRight className="btn__chevron versions-card-chevron" />
            </summary>
            <ul className="versions-list">
              {versions.map((v: PublicationVersion) => (
                <li key={v.doi} className="version-item">
                  <DoiRow doi={v.doi} />
                  <span className="publication-meta">
                    {[v.year, v.category].filter(Boolean).join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        ) : (
          <div role="presentation" onClick={(e) => e.stopPropagation()}>
            <DoiRow doi={pub.doi} />
          </div>
        )}
      </div>
      {showDetails && (
        <PublicationDetailModal
          doi={pub.doi}
          onClose={() => setShowDetails(false)}
        />
      )}
    </li>
  );
}

export default PublicationItem;
