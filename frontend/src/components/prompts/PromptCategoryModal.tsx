// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { IconArrowRight, IconClose } from "../../assets/icons";
import type { PromptOption, PromptCategoryDef } from "./promptCatalog";
import "./PromptCategoryModal.css";

interface PromptCategoryModalProps {
  category: PromptCategoryDef;
  prompts: PromptOption[];
  initialTopic: string;
  /** When false, the free-text topic field is hidden (server env TOPIC_KEYWORD_ENABLED). */
  showTopicKeyword?: boolean;
  icon?: ReactNode;
  onSelectPrompt: (prompt: PromptOption, topic: string) => void;
  onClose: () => void;
}

/**
 * Lists prompts for one category inside a modal <dialog>.
 * Handles optional topic capture (required vs optional per prompt) before invoking onSelectPrompt.
 */
function PromptCategoryModal({
  category,
  prompts,
  initialTopic,
  showTopicKeyword = true,
  icon,
  onSelectPrompt,
  onClose,
}: PromptCategoryModalProps) {
  const { t } = useTranslation();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [topic, setTopic] = useState(initialTopic);

  // Open as modal on mount (parent controls visibility by mounting this component).
  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) {
      dialog.showModal();
    }
  }, []);

  // Keep local topic in sync when the tray passes an updated initial value.
  useEffect(() => {
    setTopic(initialTopic);
  }, [initialTopic]);

  const trimmedTopic = topic.trim();
  const hasTopicAwarePrompt =
    showTopicKeyword && prompts.some((option) => option.topic !== undefined);

  const handleBackdropClick = (event: React.MouseEvent<HTMLDialogElement>) => {
    if (event.target === dialogRef.current) {
      onClose();
    }
  };

  const handleRun = (option: PromptOption) => {
    if (option.topic === "required" && trimmedTopic.length === 0) {
      return;
    }
    onSelectPrompt(option, option.topic !== undefined ? trimmedTopic : "");
  };

  return (
    <dialog
      ref={dialogRef}
      className="prompt-modal"
      tabIndex={-1}
      onClick={handleBackdropClick}
      onClose={onClose}
      aria-labelledby="prompt-modal-title"
    >
      <div className="prompt-modal__content">
        <button
          type="button"
          className="btn btn--icon prompt-modal__close"
          onClick={onClose}
          aria-label={t("prompts.modal.close")}
        >
          <IconClose />
        </button>

        <header className="prompt-modal__header">
          <h2 id="prompt-modal-title" className="prompt-modal__title">
            {icon ? <span className="prompt-modal__title-icon">{icon}</span> : null}
            {t(category.labelKey)}
          </h2>
          <p className="prompt-modal__subtitle">{t(category.descriptionKey)}</p>
        </header>

        {hasTopicAwarePrompt && (
          <div className="prompt-modal__topic">
            <label className="prompt-modal__topic-label" htmlFor="prompt-modal-topic">
              {t("prompts.modal.topicLabel")}
            </label>
            <input
              id="prompt-modal-topic"
              type="text"
              className="field-input prompt-modal__topic-input"
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              placeholder={t("prompts.modal.topicPlaceholder")}
            />
          </div>
        )}

        <ul className="prompt-modal__list">
          {prompts.length === 0 && (
            <li className="prompt-modal__empty">{t("prompts.modal.emptyCategory")}</li>
          )}
          {prompts.map((option) => {
            const label = t(option.labelKey);
            const description = t(option.tooltipKey);
            const isRequiredTopic = option.topic === "required";
            const isBlockedByTopic = isRequiredTopic && trimmedTopic.length === 0;
            return (
              <li key={option.type}>
                <button
                  type="button"
                  className={`prompt-modal__item${isBlockedByTopic ? " prompt-modal__item--disabled" : ""}`}
                  onClick={() => handleRun(option)}
                  disabled={isBlockedByTopic}
                  title={
                    isBlockedByTopic ? t("prompts.modal.topicRequiredHint") : undefined
                  }
                >
                  <div className="prompt-modal__item-text">
                    <div className="prompt-modal__item-title">
                      <span>{label}</span>
                      {showTopicKeyword && option.topic !== undefined && (
                        <span
                          className={`prompt-modal__topic-tag prompt-modal__topic-tag--${
                            isRequiredTopic ? "required" : "optional"
                          }`}
                        >
                          {isRequiredTopic
                            ? t("prompts.modal.topicRequiredBadge")
                            : t("prompts.modal.topicOptionalBadge")}
                        </span>
                      )}
                    </div>
                    <p className="prompt-modal__item-description">{description}</p>
                  </div>
                  <IconArrowRight className="prompt-modal__item-arrow" />
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </dialog>
  );
}

export default PromptCategoryModal;
