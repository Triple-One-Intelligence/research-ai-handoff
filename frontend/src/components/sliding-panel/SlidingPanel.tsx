// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from "react";
import "./SlidingPanel.css";

interface SlidingPanelProps {
  isOpen: boolean;
  onToggle: () => void;
  children: ReactNode;
}

/**
 * Responsive right-side panel with both inline toggle and collapsed edge tab.
 */
const SlidingPanel = ({ isOpen, onToggle, children }: SlidingPanelProps) => {
  return (
    <>
      <aside className={`sliding-panel ${isOpen ? "sliding-panel--open" : "sliding-panel--closed"}`}>
        <button
          className="sliding-panel-toggle"
          onClick={onToggle}
          aria-label={isOpen ? "Close panel" : "Open panel"}
        >
          {isOpen ? "›" : "‹"}
        </button>
        <div className="sliding-panel-content">
          {children}
        </div>
      </aside>

      {!isOpen && (
        <button
          className="sliding-panel-tab"
          onClick={onToggle}
          aria-label="Open panel"
        >
          ‹
        </button>
      )}
    </>
  );
};

export default SlidingPanel;
