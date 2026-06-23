// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import { IconChevronRight } from "../../assets/icons";
import "./SlidingPanel.css";

interface SlidingPanelProps {
  isOpen: boolean;
  onToggle: () => void;
  children: ReactNode;
}

const PANEL_WIDTH_KEY = "right-panel-width";
const PANEL_MIN_WIDTH = 300;
const PANEL_MAX_WIDTH = 720;
const PANEL_DEFAULT_WIDTH = 380;

function clampWidth(width: number): number {
  return Math.min(PANEL_MAX_WIDTH, Math.max(PANEL_MIN_WIDTH, width));
}

function initialWidth(): number {
  const stored = Number(localStorage.getItem(PANEL_WIDTH_KEY));
  return Number.isFinite(stored) && stored > 0 ? clampWidth(stored) : PANEL_DEFAULT_WIDTH;
}

/**
 * Responsive right-side panel with both inline toggle and collapsed edge tab.
 * On desktop the left edge is a drag handle so the panel can be resized; the
 * chosen width persists in localStorage. Below the mobile breakpoint the open
 * panel becomes a fixed overlay sheet with a backdrop (fixed width, no resize);
 * the backdrop is rendered unconditionally and CSS-gates its visibility.
 */
const SlidingPanel = ({ isOpen, onToggle, children }: SlidingPanelProps) => {
  const [width, setWidth] = useState<number>(initialWidth);
  const [dragging, setDragging] = useState(false);
  // The inline --sliding-panel-width would override the mobile media query, so
  // it is only applied on desktop viewports.
  const [isDesktop, setIsDesktop] = useState(
    () => window.matchMedia("(min-width: 768px)").matches,
  );
  const widthRef = useRef(width);
  widthRef.current = width;

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 768px)");
    const onChange = (e: MediaQueryListEvent) => setIsDesktop(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const startResize = useCallback((downEvent: ReactMouseEvent) => {
    downEvent.preventDefault();
    setDragging(true);
    const onMove = (e: MouseEvent) => {
      setWidth(clampWidth(window.innerWidth - e.clientX));
    };
    const onUp = () => {
      setDragging(false);
      localStorage.setItem(PANEL_WIDTH_KEY, String(widthRef.current));
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }, []);

  return (
    <div
      className={`sliding-panel-root ${dragging ? "sliding-panel-root--dragging" : ""}`}
      style={isDesktop ? ({ "--sliding-panel-width": `${width}px` } as CSSProperties) : undefined}
    >
      <div
        className={`sliding-panel-backdrop ${isOpen ? "sliding-panel-backdrop--visible" : ""}`}
        onClick={onToggle}
        aria-hidden="true"
      />
      <aside
        className={`sliding-panel ${isOpen ? "sliding-panel--open" : "sliding-panel--closed"}`}
        aria-hidden={!isOpen}
      >
        {isDesktop && isOpen && (
          <div
            className="sliding-panel-resizer"
            onMouseDown={startResize}
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize panel"
            title="Drag to resize"
          />
        )}
        <div id="sliding-panel-content" className="sliding-panel-content">
          {children}
        </div>
      </aside>

      <button
        type="button"
        className={`btn btn--icon sliding-panel-handle ${isOpen ? "sliding-panel-handle--open" : "sliding-panel-handle--closed"}`}
        onClick={onToggle}
        aria-expanded={isOpen}
        aria-controls="sliding-panel-content"
        aria-label={isOpen ? "Close panel" : "Open panel"}
      >
        <IconChevronRight className="sliding-panel-handle__icon" aria-hidden />
      </button>
    </div>
  );
};

export default SlidingPanel;
