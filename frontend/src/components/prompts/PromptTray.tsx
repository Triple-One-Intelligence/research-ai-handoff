// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from "react-i18next";
import type { EntityRef, PromptType } from "../../types/types";
import PromptButton from "./PromptButton";
import "./PromptButton.css";
import "./PromptTray.css";

interface PromptTrayProps {
  entity: EntityRef | null;
  onSelectPrompt: (promptType: string, promptLabel: string) => void;
  isGenerating: boolean;
  variant: "large" | "small";
  onStop?: () => void;
}

const PERSON_PROMPT_OPTIONS: { type: PromptType; icon: string; labelKey: string }[] = [
  { type: "executiveSummary", icon: "📄", labelKey: "leftPanel.executiveSummary" },
  { type: "laymanSummary", icon: "📖", labelKey: "leftPanel.laymanSummary" },
  { type: "cv", icon: "🧾", labelKey: "leftPanel.cv" },
  { type: "topOrganizations", icon: "🏢", labelKey: "leftPanel.topOrganizations" },
  { type: "topCollaborators", icon: "🤝", labelKey: "leftPanel.topCollaborators" },
  { type: "recentPublications", icon: "📚", labelKey: "leftPanel.recentPublications" },
];

const ORG_PROMPT_OPTIONS: { type: PromptType; icon: string; labelKey: string }[] = [
  { type: "executiveSummary", icon: "📄", labelKey: "leftPanel.executiveSummary" },
  { type: "laymanSummary", icon: "📖", labelKey: "leftPanel.laymanSummary" },
  { type: "topOrganizations", icon: "🏢", labelKey: "leftPanel.topOrganizationsOrganization" },
  { type: "topCollaborators", icon: "👥", labelKey: "leftPanel.topCollaboratorsOrganization" },
  { type: "recentPublications", icon: "📚", labelKey: "leftPanel.recentPublications" },
];

/**
 * Presents localized prompt actions for the current entity type and generation state.
 *
 * The component resolves prompt text lazily per click so it always uses the
 * latest language and selected entity context.
 */
const PromptTray = ({ entity, onSelectPrompt, isGenerating, variant, onStop }: PromptTrayProps) => {
  const { t } = useTranslation();

  const promptOptions = (entity?.type === "organization" ? ORG_PROMPT_OPTIONS : PERSON_PROMPT_OPTIONS);
  const disabled = isGenerating || entity === null;

  return (
    <div className={`prompt-tray prompt-tray--${variant}`}>
      {promptOptions.map((option) => {
        const label = t(option.labelKey);
        return (
          <PromptButton
            key={option.type}
            label={label}
            icon={option.icon}
            onClick={() => onSelectPrompt(option.type, label)}
            disabled={disabled}
            variant={variant}
          />
        );
      })}
      {isGenerating && onStop && (
        <button className="prompt-tray-stop-btn" onClick={onStop}>
          {t("leftPanel.stopButton")}
        </button>
      )}
    </div>
  );
};

export default PromptTray;
