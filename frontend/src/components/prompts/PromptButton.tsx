// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

interface PromptButtonProps {
  label: string;
  icon: string;
  onClick: () => void;
  disabled?: boolean;
  variant: 'large' | 'small';
}

/**
 * Renders one prompt action button with a compact/large presentation variant.
 */
const PromptButton = ({ label, icon, onClick, disabled, variant }: PromptButtonProps) => {
  return (
    <button
      className={`prompt-btn prompt-btn--${variant}`}
      onClick={onClick}
      disabled={disabled}
    >
      <span className="prompt-icon">{icon}</span>
      {label}
    </button>
  );
};

export default PromptButton;
