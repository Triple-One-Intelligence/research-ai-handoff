// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { SourceRef } from "./citations";
import PublicationDetailModal from "../publicationPopUp/PublicationDetailModal";

interface ReferencesBoxProps {
  sources: SourceRef[];
  citedNumbers: number[];
  turnId: string;
  // Narrative-synthesis pipelines retrieve broadly but cite sparsely, so they default this
  // to true to show every retrieved document up front. The user can still collapse to cited-only.
  showAllSources?: boolean;
}

/**
 * Compact, sleek list of cited documents shown beneath the AI answer.
 *
 * Shows cited sources by default. If uncited sources are present, a "Show all"
 * toggle allows the user to see the full context the AI had access to, which
 * explains any gaps in citation numbering.
 */
// Cited sources shown before the "show all used" expansion. Zero: the box is
// just a slim header with the two buttons until the reader asks for the list.
const COLLAPSED_USED_COUNT = 0;

const ReferencesBox: React.FC<ReferencesBoxProps> = ({ sources, citedNumbers, turnId, showAllSources = false }) => {
  const { t } = useTranslation();
  const [showAllUsed, setShowAllUsed] = useState(showAllSources);
  const [showUnused, setShowUnused] = useState(false);
  const [openDoi, setOpenDoi] = useState<string | null>(null);

  // Inline citation clicks (AiOutputBox) ask this box to expand and scroll to
  // the reference — the list is collapsed by default so the anchor element
  // only exists after expansion.
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<{ turnId: string; n: number }>).detail;
      if (!detail || detail.turnId !== turnId) return;
      setShowAllUsed(true);
      if (!citedNumbers.includes(detail.n)) setShowUnused(true);
      window.setTimeout(() => {
        const el = document.getElementById(`${turnId}-ref-${detail.n}`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
          el.classList.add("references-box__item--flash");
          window.setTimeout(
            () => el.classList.remove("references-box__item--flash"),
            1200,
          );
        }
      }, 60);
    };
    window.addEventListener("references-reveal", handler);
    return () => window.removeEventListener("references-reveal", handler);
  }, [turnId, citedNumbers]);

  if (sources.length === 0) return null;

  const citedSet = new Set(citedNumbers);

  // De-duplicate by number, keep first occurrence; sort ascending.
  const seen = new Set<number>();
  const unique = sources.filter((s) => {
    if (seen.has(s.n)) return false;
    seen.add(s.n);
    return true;
  });
  unique.sort((a, b) => a.n - b.n);

  const citedSources = unique.filter((s) => citedSet.has(s.n));
  const uncitedSources = unique.filter((s) => !citedSet.has(s.n));
  const visibleUsed = showAllUsed ? citedSources : citedSources.slice(0, COLLAPSED_USED_COUNT);
  const visibleSources = showUnused ? [...visibleUsed, ...uncitedSources] : visibleUsed;
  const hasUncited = uncitedSources.length > 0;

  return (
    <aside className="references-box" aria-label={t("outputbox.referencesHeading")}>
      <div className="references-box__header">
        <h4 className="references-box__heading">{t("outputbox.referencesHeading")}</h4>
        {citedSources.length > 0 && (
          <button
            type="button"
            className="btn btn--xs"
            onClick={() => setShowAllUsed(!showAllUsed)}
          >
            {showAllUsed
              ? t("outputbox.collapseUsedSources")
              : t("outputbox.showAllUsedSources", { count: citedSources.length })}
          </button>
        )}
        {hasUncited && (
          <button
            type="button"
            className="btn btn--xs"
            onClick={() => {
              if (showUnused) {
                setShowUnused(false);
              } else {
                // "Show all" means everything: expand the used list too.
                setShowUnused(true);
                setShowAllUsed(true);
              }
            }}
          >
            {showUnused
              ? t("outputbox.hideUnusedSources", { count: uncitedSources.length })
              : t("outputbox.showAllSources", { count: unique.length })}
          </button>
        )}
      </div>
      <ol className="references-box__list">
        {visibleSources.map((s) => (
          <li
            key={s.n}
            id={`${turnId}-ref-${s.n}`}
            className={`references-box__item ${!citedSet.has(s.n) ? "references-box__item--unused" : ""}`}
            value={s.n}
          >
            {s.doi ? (
              <button
                type="button"
                className="references-box__link"
                onClick={() => setOpenDoi(s.doi!)}
                title={t("outputbox.openSourceTitle")}
              >
                {s.title}
              </button>
            ) : s.url ? (
              <a
                className="references-box__link"
                href={s.url}
                target="_blank"
                rel="noopener noreferrer"
                title={t("outputbox.openSourceTitle")}
              >
                {s.title}
              </a>
            ) : (
              <span className="references-box__title">{s.title}</span>
            )}
            {!citedSet.has(s.n) && (
              <span
                className="references-box__unused-tag"
                title={t("outputbox.unusedSourceTooltip")}
              >
                {t("outputbox.unusedSourceTag")}
              </span>
            )}
          </li>
        ))}
      </ol>
      {openDoi && (
        <PublicationDetailModal doi={openDoi} onClose={() => setOpenDoi(null)} />
      )}
    </aside>
  );
};

export default ReferencesBox;
