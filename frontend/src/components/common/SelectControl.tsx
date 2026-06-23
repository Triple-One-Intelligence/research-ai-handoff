// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import {
  Children,
  isValidElement,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type CSSProperties,
  type ReactNode,
  type SelectHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { IconChevronRight } from "../../assets/icons";

type SelectControlProps = SelectHTMLAttributes<HTMLSelectElement> & {
  /** Shown on the closed trigger; defaults to the selected option label. */
  summaryLabel?: string;
  /** Detached dropdown panel overlaid via portal (header, toolbar sort, etc.). */
  detached?: boolean;
  /**
   * Floating popover: separated from the trigger with its own frame, right-aligned
   * and clamped to the viewport (language selector in the header).
   */
  floating?: boolean;
  /** Full-width trigger and panel; set false for compact inline triggers. */
  fullWidth?: boolean;
};

type ParsedOption = {
  value: string;
  label: string;
  short?: string;
};

/** Close other open pickers when one is opened. */
const openPickers = new Map<string, () => void>();

const POPOVER_MIN_WIDTH = 140;

function parseOptions(children: ReactNode): ParsedOption[] {
  const options: ParsedOption[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child) || child.type !== "option") return;
    const props = child.props as {
      value?: string;
      children?: ReactNode;
      "data-short"?: string;
    };
    const value = props.value ?? "";
    const label =
      props.children != null ? String(props.children) : value;
    const short = props["data-short"];
    options.push({ value, label, short });
  });
  return options;
}

const VIEWPORT_MARGIN = 8;
const FLOATING_GAP = 4;

function panelPosition(
  anchor: DOMRect,
  fullWidth: boolean,
  floating: boolean,
): CSSProperties {
  const width = Math.round(
    fullWidth ? anchor.width : Math.max(anchor.width, POPOVER_MIN_WIDTH),
  );

  if (floating) {
    let left = anchor.right - width;
    left = Math.max(
      VIEWPORT_MARGIN,
      Math.min(left, window.innerWidth - width - VIEWPORT_MARGIN),
    );
    return {
      position: "fixed",
      top: Math.round(anchor.bottom + FLOATING_GAP),
      left: Math.round(left),
      width,
      zIndex: 1000,
    };
  }

  return {
    position: "fixed",
    top: Math.round(anchor.bottom),
    left: Math.round(anchor.left),
    width,
    zIndex: 1000,
  };
}

/**
 * Toolbar sort/filter picker using the same disclosure pattern as section filter
 * options — open state, chevron, and highlight follow native <details> behavior.
 */
export function SelectControl({
  className,
  value,
  onChange,
  disabled,
  children,
  id,
  name,
  summaryLabel,
  detached = false,
  floating = false,
  fullWidth = true,
  "aria-label": ariaLabel,
}: SelectControlProps) {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const pickerId = useId();
  const [anchorRect, setAnchorRect] = useState<DOMRect | null>(null);
  const options = useMemo(() => parseOptions(children), [children]);
  const selectedValue = value != null ? String(value) : "";
  const selectedOption = options.find((option) => option.value === selectedValue);
  const selectedLabel =
    selectedOption?.label ?? selectedValue;
  const triggerLabel = summaryLabel ?? selectedLabel;

  const rootClass = [
    "select-disclosure",
    detached ? "select-disclosure--popover" : "",
    floating ? "select-disclosure--floating" : "",
    fullWidth ? "" : "select-disclosure--inline",
    className ?? "",
  ]
    .filter(Boolean)
    .join(" ");

  const summaryClass = [
    "btn",
    "btn--sm",
    "btn--disclosure",
    fullWidth ? "btn--block" : "",
    "select-disclosure-summary",
  ]
    .filter(Boolean)
    .join(" ");

  const emitChange = (newValue: string) => {
    onChange?.({
      target: { value: newValue, name },
      currentTarget: { value: newValue, name },
    } as ChangeEvent<HTMLSelectElement>);
  };

  const close = useCallback(() => {
    if (detailsRef.current) detailsRef.current.open = false;
    setAnchorRect(null);
  }, []);

  const selectOption = (optionValue: string) => {
    if (optionValue !== selectedValue) emitChange(optionValue);
    close();
  };

  const updateAnchor = useCallback(() => {
    const summary = detailsRef.current?.querySelector("summary");
    if (summary) setAnchorRect(summary.getBoundingClientRect());
  }, []);

  useEffect(() => {
    openPickers.set(pickerId, close);
    return () => {
      openPickers.delete(pickerId);
    };
  }, [pickerId, close]);

  useEffect(() => {
    const handlePointerDownOutside = (event: PointerEvent) => {
      const details = detailsRef.current;
      if (!details?.open) return;
      const target = event.target as Node;
      if (details.contains(target)) return;
      if (panelRef.current?.contains(target)) return;
      close();
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const details = detailsRef.current;
      if (!details?.open) return;
      close();
    };

    document.addEventListener("pointerdown", handlePointerDownOutside, true);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDownOutside, true);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [close]);

  useEffect(() => {
    if (!detached || !anchorRect) return;

    const reposition = () => updateAnchor();
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [detached, anchorRect, updateAnchor]);

  const handleToggle = (open: boolean) => {
    if (open) {
      for (const [id, closeOther] of openPickers) {
        if (id !== pickerId) closeOther();
      }
      if (detached) updateAnchor();
    } else {
      setAnchorRect(null);
    }
  };

  const optionButtons = options.map((option) => (
    <button
      key={option.value || "__empty__"}
      type="button"
      role="radio"
      aria-checked={option.value === selectedValue}
      disabled={disabled}
      className={
        option.short
          ? "select-disclosure-option select-disclosure-option--with-code"
          : "select-disclosure-option"
      }
      onClick={() => selectOption(option.value)}
    >
      {option.short ? (
        <>
          <span className="select-disclosure-option__code">{option.short}</span>
          <span className="select-disclosure-option__label">{option.label}</span>
        </>
      ) : (
        <span className="select-disclosure-option__label">{option.label}</span>
      )}
    </button>
  ));

  const renderOptionsPanel = () => (
    <div
      ref={panelRef}
      className={
        detached
          ? floating
            ? "select-disclosure-body select-disclosure-body--floating"
            : "select-disclosure-body select-disclosure-body--portaled"
          : "select-disclosure-body"
      }
      style={
        detached && anchorRect
          ? panelPosition(anchorRect, fullWidth, floating)
          : undefined
      }
      role="radiogroup"
      aria-label={ariaLabel}
      id={id ? `${id}-listbox` : undefined}
    >
      {optionButtons}
    </div>
  );

  return (
    <>
      <details
        ref={detailsRef}
        className={rootClass}
        onToggle={(e) => handleToggle(e.currentTarget.open)}
      >
        <summary
          className={summaryClass}
          aria-label={ariaLabel}
          aria-disabled={disabled || undefined}
          onClick={(e) => {
            if (disabled) e.preventDefault();
          }}
        >
          <span className="select-disclosure-summary__label">{triggerLabel}</span>
          <IconChevronRight className="btn__chevron" aria-hidden />
        </summary>
        {!detached && renderOptionsPanel()}
      </details>
      {detached &&
        anchorRect &&
        createPortal(renderOptionsPanel(), document.body)}
    </>
  );
}
