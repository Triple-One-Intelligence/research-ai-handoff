// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from "react";
import { IconChevronRight } from "../../../assets/icons";

type SectionOptionsPanelProps = {
  summary: string;
  children: ReactNode;
  className?: string;
};

/**
 * Generic collapsible container for per-section controls (sort/filter options)
 * rendered as a disclosure row inside a section card toolbar.
 */
function SectionOptionsPanel({
  summary,
  children,
  className,
}: SectionOptionsPanelProps) {
  const rootClass = className
    ? `right-panel-section-options ${className}`
    : "right-panel-section-options";
  return (
    <details className={rootClass}>
      <summary className="btn btn--sm btn--disclosure btn--block right-panel-section-options-summary">
        <span className="right-panel-section-options-summary__label">{summary}</span>
        <IconChevronRight className="btn__chevron" aria-hidden />
      </summary>
      <div className="right-panel-section-options-body">{children}</div>
    </details>
  );
}

export default SectionOptionsPanel;
