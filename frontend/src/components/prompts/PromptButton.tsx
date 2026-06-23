// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from "react";
import { IconArrowRight } from "../../assets/icons";

interface PromptButtonProps {
  label: string;
  description?: string;
  icon?: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  variant: "large" | "small";
  tooltip?: string;
}

/**
 * Renders one prompt action button with a compact/large presentation variant.
 */
const PromptButton = ({
  label,
  description,
  icon,
  onClick,
  disabled,
  variant,
  tooltip,
}: PromptButtonProps) => {
  if (variant === "small") {
    return (
      <button
        type="button"
        className="btn btn--sm prompt-btn prompt-btn--sm"
        onClick={onClick}
        disabled={disabled}
        title={tooltip}
        aria-label={tooltip ? `${label} — ${tooltip}` : undefined}
      >
        {icon ? <span className="btn__icon">{icon}</span> : null}
        <span className="btn__label">{label}</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      className="btn btn--lg prompt-btn prompt-btn--lg"
      onClick={onClick}
      disabled={disabled}
      title={tooltip}
      aria-label={tooltip ? `${label} — ${tooltip}` : undefined}
    >
      {icon ? <span className="btn__icon">{icon}</span> : null}
      <div className="btn__body">
        <span className="btn__title">{label}</span>
        {description ? <span className="btn__description">{description}</span> : null}
      </div>
      <IconArrowRight className="btn__arrow" />
    </button>
  );
};

export default PromptButton;
