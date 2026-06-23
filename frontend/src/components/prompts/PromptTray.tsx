// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { EntityRef } from "../../types/types";
import PromptButton from "./PromptButton";
import PromptCategoryModal from "./PromptCategoryModal";
import {
  PROMPT_CATEGORIES,
  getPromptsForEntity,
  groupPromptsByCategory,
  type PromptCategoryDef,
  type PromptCategoryId,
  type PromptOption,
} from "./promptCatalog";
import {
  IconDocument,
  IconPeople,
  IconPublicationPrompt,
  IconSearchPrompt,
} from "../../assets/icons";
import { useEnabledPrompts, useTopicKeywordEnabled } from "../../services/appConfig";
import "./PromptTray.css";

interface PromptTrayProps {
  entity: EntityRef | null;
  onSelectPrompt: (promptType: string, promptLabel: string, topic: string) => void;
  isGenerating: boolean;
  variant: "large" | "small";
  onStop?: () => void;
  /** When set, all prompts are disabled and this text explains why (e.g. external entity). */
  disabledReason?: string;
}

const CATEGORY_ICON: Record<
  PromptCategoryId,
  React.ComponentType<{ className?: string }>
> = {
  profiles: IconDocument,
  collaborations: IconPeople,
  publications: IconPublicationPrompt,
  general: IconSearchPrompt,
};

const LARGE_PROMPT_SELECTOR = ".prompt-btn--lg";

/**
 * Presents localized prompt actions for the current entity type and generation state.
 *
 * The component resolves prompt text lazily per click so it always uses the
 * latest language and selected entity context.
 */
const PromptTray = ({ entity, onSelectPrompt, isGenerating, variant, onStop, disabledReason }: PromptTrayProps) => {
  const { t, i18n } = useTranslation();
  const [openCategoryId, setOpenCategoryId] = useState<PromptCategoryId | null>(null);
  const [topic, setTopic] = useState("");
  const trayRef = useRef<HTMLDivElement>(null);

  // Server-driven allow-list (env ENABLED_PROMPTS); null = no restriction, show all.
  const enabledPrompts = useEnabledPrompts();
  // Server-driven switch (env TOPIC_KEYWORD_ENABLED) for the popup's topic field.
  const topicKeywordEnabled = useTopicKeywordEnabled();
  const prompts = useMemo(() => {
    const all = getPromptsForEntity(entity?.type);
    return enabledPrompts ? all.filter((p) => enabledPrompts.includes(p.type)) : all;
  }, [entity?.type, enabledPrompts]);
  const groupedPrompts = useMemo(() => groupPromptsByCategory(prompts), [prompts]);

  const visibleCategories: PromptCategoryDef[] = PROMPT_CATEGORIES.filter((category) => {
    const bucket = groupedPrompts.get(category.id);
    return bucket !== undefined && bucket.length > 0;
  });

  const disabled = isGenerating || entity === null || Boolean(disabledReason);

  const activeCategory = openCategoryId
    ? visibleCategories.find((category) => category.id === openCategoryId) ?? null
    : null;
  const activePrompts = activeCategory ? (groupedPrompts.get(activeCategory.id) ?? []) : [];
  const ActiveIcon = activeCategory ? CATEGORY_ICON[activeCategory.id] : null;

  const handleSelectPrompt = (option: PromptOption, selectedTopic: string) => {
    setTopic(selectedTopic);
    setOpenCategoryId(null);
    onSelectPrompt(option.type, t(option.labelKey), selectedTopic);
  };

  const equalizeLargePromptHeights = useCallback(() => {
    const tray = trayRef.current;
    if (!tray) return;

    const buttons = tray.querySelectorAll<HTMLElement>(LARGE_PROMPT_SELECTOR);
    buttons.forEach((button) => {
      button.style.minHeight = "";
    });

    if (buttons.length === 0) return;

    let maxHeight = 0;
    buttons.forEach((button) => {
      maxHeight = Math.max(maxHeight, button.offsetHeight);
    });

    if (maxHeight === 0) return;

    const height = `${maxHeight}px`;
    buttons.forEach((button) => {
      button.style.minHeight = height;
    });
  }, []);

  useLayoutEffect(() => {
    if (variant !== "large") {
      const tray = trayRef.current;
      if (tray) {
        tray.querySelectorAll<HTMLElement>(LARGE_PROMPT_SELECTOR).forEach((button) => {
          button.style.minHeight = "";
        });
      }
      return;
    }

    equalizeLargePromptHeights();

    const tray = trayRef.current;
    if (!tray) return;

    const observer = new ResizeObserver(equalizeLargePromptHeights);
    observer.observe(tray);
    tray.querySelectorAll<HTMLElement>(LARGE_PROMPT_SELECTOR).forEach((button) => {
      observer.observe(button);
    });

    return () => observer.disconnect();
  }, [variant, entity?.type, i18n.language, visibleCategories.length, equalizeLargePromptHeights]);

  return (
    <div className={`prompt-tray-wrapper prompt-tray-wrapper--${variant}`}>
      {disabledReason && (
        <p className="prompt-tray-disabled-note" role="note">
          {disabledReason}
        </p>
      )}
      <div ref={trayRef} className={`prompt-tray prompt-tray--${variant}`}>
        {visibleCategories.map((category) => {
          const label = t(category.labelKey);
          const description = variant === "large" ? t(category.descriptionKey) : undefined;
          const IconComponent = CATEGORY_ICON[category.id];
          const docsRef = t("prompts.tooltips.docsReference", { link: t("header.docsLink") });
          const tooltip = `${description ?? ""}\n${docsRef}`.trim();
          return (
            <PromptButton
              key={category.id}
              label={label}
              description={description}
              icon={<IconComponent />}
              onClick={() => setOpenCategoryId(category.id)}
              disabled={disabled}
              variant={variant}
              tooltip={tooltip}
            />
          );
        })}
        {isGenerating && onStop ? (
          <button type="button" className="btn btn--sm btn--stop prompt-tray-stop" onClick={onStop}>
            {t("buttons.stopButton")}
          </button>
        ) : null}
      </div>

      {activeCategory ? (
        <PromptCategoryModal
          category={activeCategory}
          prompts={activePrompts}
          initialTopic={topic}
          showTopicKeyword={topicKeywordEnabled}
          icon={ActiveIcon ? <ActiveIcon /> : undefined}
          onSelectPrompt={handleSelectPrompt}
          onClose={() => setOpenCategoryId(null)}
        />
      ) : null}
    </div>
  );
};

export default PromptTray;
