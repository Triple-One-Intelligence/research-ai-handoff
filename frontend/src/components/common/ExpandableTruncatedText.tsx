// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import './ExpandableTruncatedText.css';

type ExpandableTruncatedTextProps = {
  text: string;
  className?: string;
  lines?: 1 | 2;
  as?: 'span' | 'h2';
  expandLabel: string;
  collapseLabel: string;
  showToggle?: boolean;
};

function ExpandableTruncatedText({
  text,
  className,
  lines = 1,
  as = 'span',
  expandLabel,
  collapseLabel,
  showToggle = true,
}: ExpandableTruncatedTextProps) {
  const [expandedText, setExpandedText] = useState<string | null>(null);
  const [isTruncated, setIsTruncated] = useState(false);
  const textRef = useRef<HTMLSpanElement | HTMLHeadingElement | null>(null);
  const isExpanded = expandedText === text;
  const truncatedClass = lines === 2 ? 'expandable-truncated-text__collapsed-2' : 'expandable-truncated-text__collapsed-1';
  const contentClassName = className
    ? `${className} ${isExpanded ? 'expandable-truncated-text__full' : truncatedClass}`
    : isExpanded
      ? 'expandable-truncated-text__full'
      : truncatedClass;

  useEffect(() => {
    const textNode = textRef.current;
    if (!textNode) return;

    const recalc = () => {
      if (isExpanded) return;
      if (textNode.clientWidth <= 0 || textNode.clientHeight <= 0) {
        setIsTruncated(false);
        return;
      }
      // Compare rendered box size to scroll size; the small +1 tolerance
      // avoids flicker from sub-pixel rounding differences.
      const truncated = lines === 1
        ? textNode.scrollWidth > textNode.clientWidth + 1
        : textNode.scrollHeight > textNode.clientHeight + 1;
      setIsTruncated((prev) => (prev === truncated ? prev : truncated));
      if (!truncated) setExpandedText(null);
    };

    recalc();
    // While expanded we intentionally keep the toggle visible and skip resize
    // observation to avoid collapsing the text during container resizes.
    if (isExpanded || typeof ResizeObserver === 'undefined') return;
    let rafId = 0;
    const observer = new ResizeObserver(() => {
      window.cancelAnimationFrame(rafId);
      rafId = window.requestAnimationFrame(recalc);
    });
    observer.observe(textNode);
    return () => {
      window.cancelAnimationFrame(rafId);
      observer.disconnect();
    };
  }, [text, lines, isExpanded]);

  const onToggleClick = (event: ReactMouseEvent<HTMLButtonElement>) => {
    // This control can live inside clickable list items; prevent parent row
    // click handlers from firing when users only toggle text expansion.
    event.preventDefault();
    event.stopPropagation();
    setExpandedText((prev) => (prev === text ? null : text));
  };

  const onToggleKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.stopPropagation();
    }
  };

  const Tag = as;
  const textElement = (
    <Tag
      ref={(element) => { textRef.current = element; }}
      className={contentClassName}
      title={text}
    >
      {text}
    </Tag>
  );

  return (
    <div className="expandable-truncated-text">
      <div className="expandable-truncated-text__content-wrap">{textElement}</div>
      {showToggle && isTruncated ? (
        <button
          type="button"
          className={`expandable-truncated-text__toggle ${isExpanded ? 'expandable-truncated-text__toggle--expanded' : ''}`}
          aria-label={isExpanded ? collapseLabel : expandLabel}
          aria-expanded={isExpanded}
          onClick={onToggleClick}
          onKeyDown={onToggleKeyDown}
        >
          {isExpanded ? (
            <svg
              className="expandable-truncated-text__collapse-icon"
              width="12"
              height="12"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <polyline points="18 15 12 9 6 15" />
            </svg>
          ) : (
            '...'
          )}
        </button>
      ) : null}
    </div>
  );
}

export default ExpandableTruncatedText;
