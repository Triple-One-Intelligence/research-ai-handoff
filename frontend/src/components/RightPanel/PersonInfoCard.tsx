// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { AffiliationPeriod, PersonInfo } from "../../types/types";

type PersonInfoCardProps = {
  info: PersonInfo | null;
};

// "2014-01-01".."2019-06-30" → "2014–2019"; open-ended current periods → "2014–".
function formatPeriod(aff: AffiliationPeriod): string {
  const startYear = aff.start ? aff.start.slice(0, 4) : "";
  const endYear = aff.current ? "" : aff.end ? aff.end.slice(0, 4) : "";
  if (!startYear && !endYear) return "";
  return `${startYear}–${endYear}`;
}

function AffiliationList({ items }: { items: AffiliationPeriod[] }) {
  return (
    <ul className="person-info-history">
      {items.map((aff, index) => {
        const period = formatPeriod(aff);
        return (
          <li key={`${aff.name}-${index}`}>
            {aff.name}
            {period && <span className="person-info-period"> ({period})</span>}
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Compact entity-info card shown above the connection sections for a selected person.
 *
 * Always visible: name variant, organization/department, output count, and the
 * CURRENT affiliations. The long tail — ORCID, Scopus, past affiliations — sits
 * behind a "more details" toggle so the card stays short by default.
 *
 * Returns null when there is nothing meaningful to show, so the panel collapses cleanly.
 */
const PersonInfoCard = ({ info }: PersonInfoCardProps) => {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  if (!info) return null;

  const hasDepartment = info.departments.length > 0;
  const showOrganization = info.is_uu || Boolean(info.organization);
  const affiliations = (info.affiliations ?? []).filter((a) => a.name);
  const currentAffiliations = affiliations.filter((a) => a.current);
  const pastAffiliations = affiliations.filter((a) => !a.current);
  const hasMoreDetails =
    Boolean(info.orcid) || Boolean(info.scopus_id) || pastAffiliations.length > 0;

  if (!hasDepartment && !showOrganization && !info.orcid && affiliations.length === 0) {
    return null;
  }

  return (
    <dl className="person-info-card">
      {info.name_variant && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.alsoKnownAs")}</dt>
          <dd className="person-info-value">{info.name_variant}</dd>
        </div>
      )}
      {showOrganization && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.organization")}</dt>
          <dd className="person-info-value">
            {info.is_uu ? t("personInfo.uu_name") : info.organization}
          </dd>
        </div>
      )}
      {hasDepartment && (
        <div className="person-info-row">
          <dt className="person-info-label">
            {info.departments.length > 1
              ? t("personInfo.departments")
              : t("personInfo.department")}
          </dt>
          <dd className="person-info-value">{info.departments.join(", ")}</dd>
        </div>
      )}
      {typeof info.n_outputs === "number" && info.n_outputs > 0 && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.outputs")}</dt>
          <dd className="person-info-value">{info.n_outputs}</dd>
        </div>
      )}
      {currentAffiliations.length > 0 && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.currentAffiliations")}</dt>
          <dd className="person-info-value">
            <AffiliationList items={currentAffiliations} />
          </dd>
        </div>
      )}
      {expanded && info.orcid && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.orcid")}</dt>
          <dd className="person-info-value">
            <a
              className="person-info-link"
              href={`https://orcid.org/${info.orcid}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {info.orcid}
            </a>
          </dd>
        </div>
      )}
      {expanded && info.scopus_id && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.scopus")}</dt>
          <dd className="person-info-value">
            <a
              className="person-info-link"
              href={`https://www.scopus.com/authid/detail.uri?authorId=${info.scopus_id}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {info.scopus_id}
            </a>
          </dd>
        </div>
      )}
      {expanded && pastAffiliations.length > 0 && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.pastAffiliations")}</dt>
          <dd className="person-info-value">
            <AffiliationList items={pastAffiliations} />
          </dd>
        </div>
      )}
      {hasMoreDetails && (
        <div className="person-info-row person-info-row--toggle">
          <dd className="person-info-value">
            <button
              type="button"
              className="person-info-toggle"
              onClick={() => setExpanded((v) => !v)}
              aria-expanded={expanded}
            >
              {expanded ? t("personInfo.showLess") : t("personInfo.showMore")}
              <span className={expanded ? "person-info-chevron person-info-chevron--open" : "person-info-chevron"} aria-hidden>
                ▾
              </span>
            </button>
          </dd>
        </div>
      )}
    </dl>
  );
};

export default PersonInfoCard;
