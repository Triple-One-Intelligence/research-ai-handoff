// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState, useEffect, useCallback, useRef } from "react";
import { useParams } from "react-router";
import toast from "react-hot-toast";
import { useTranslation } from "react-i18next";
import { useStreamingResponse } from "../../hooks/useStreamingResponse";
import { AiOutputHistory } from "../../components/ai-output/AiOutputHistory";
import { CopyrightFooter } from "../../components/footer/CopyrightFooter";
import { RightPanel } from "../../components/RightPanel";
import { Header } from "../../components/header/Header";
import SearchBar from "../../components/searchbar/SearchBar";
import BreadcrumbTrail from "../../components/breadcrumb/BreadcrumbTrail";
import PromptTray from "../../components/prompts/PromptTray";
import { usePersonInfo } from "../../hooks/usePersonInfo";
import { useOrgInfo } from "../../hooks/useOrgInfo";
import SlidingPanel from "../../components/sliding-panel/SlidingPanel";
import { IconChevronRight } from "../../assets/icons";
import type { EntityRef } from "../../types/types";
import { fetchHighlights } from "../../api";
import "./Entity.css";
import { useEntity } from "../../hooks/fetchEntity";
import NotFound from "../not-found/NotFound";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import { pushBreadcrumb, useBreadcrumb } from "../../hooks/useBreadcrumb";
import { useIsMobile } from "../../hooks/useMediaQuery";

/**
 * Entity detail page coordinating prompt generation UI and connections side panel.
 * Per-turn debug panels are rendered by AiOutputHistory (VITE_DEBUG-gated there).
 */
const Entity = () => {
  const { t } = useTranslation();
  const { type, id } = useParams();
  const isMobile = useIsMobile();
  const [panelOpen, setPanelOpen] = useState(() => !isMobile);
  const [smallTrayOpen, setSmallTrayOpen] = useState(false);

  useEffect(() => {
    setPanelOpen(!isMobile);
  }, [isMobile]);
  const { entity, notFound } = useEntity(type, id);
  useDocumentTitle(entity?.label);
  // External (non-Pure) researchers have OpenAlex-only data: incomplete record,
  // so AI prompts are disabled and a notice explains the limits.
  const personInfo = usePersonInfo(entity);
  const orgInfo = useOrgInfo(entity);
  const isExternalPerson =
    entity?.type === "person" && personInfo != null && !personInfo.is_uu;
  const isExternalOrg =
    entity?.type === "organization" && orgInfo != null && !orgInfo.is_uu;
  const isExternalEntity = isExternalPerson || isExternalOrg;
  const trail = useBreadcrumb();
  const { turns, isGenerating, handlePipeline, handleStop, removeTurn, restoreTurn } = useStreamingResponse(entity);
  const [mentionedEntities, setMentionedEntities] = useState<EntityRef[]>([]);
  const activeEntityKeyRef = useRef<string | null>(null);
  const undoToastIdsRef = useRef<Set<string>>(new Set());
  const undoToastCleanupTimersRef = useRef<Map<string, number>>(new Map());
  const activeEntityKey = entity ? `${entity.type}:${entity.id}` : null;

  useEffect(() => {
    activeEntityKeyRef.current = activeEntityKey;
  }, [activeEntityKey]);

  useEffect(() => {
    for (const timerId of undoToastCleanupTimersRef.current.values()) {
      window.clearTimeout(timerId);
    }
    undoToastCleanupTimersRef.current.clear();
    for (const toastId of undoToastIdsRef.current) {
      toast.dismiss(toastId);
    }
    undoToastIdsRef.current.clear();
  }, [activeEntityKey]);

  // Keep the small prompt tray expanded while generation is happening so the
  // Stop button stays reachable on mobile, where the tray is collapsed by default.
  useEffect(() => {
    if (isGenerating) setSmallTrayOpen(true);
  }, [isGenerating]);

  // Mirror the RightPanel's year filter so pipeline requests retrieve the same publication
  // set the user is currently viewing. A ref (not state) avoids re-rendering the whole
  // page every keystroke — we only read it at click-time.
  const yearFilterRef = useRef<{ from: number | undefined; to: number | undefined }>({
    from: undefined,
    to: undefined,
  });
  const handleYearFilterChange = useCallback(
    (from: number | undefined, to: number | undefined) => {
      yearFilterRef.current = { from, to };
    },
    [],
  );

  // Wraps useStreamingResponse.handlePipeline so the current year filter is injected
  // into every pipeline call without threading it through PromptTray's prop chain.
  // `prompt` is optional because PromptTray only passes (type, label) — the frontend
  // relies on the backend's language-aware default prompt (get_pipeline_prompt). We pass
  // an empty string downstream so the hook treats it as "no override" and the router
  // falls back to the default.
  const handlePromptWithFilter = useCallback(
    (promptType: string, promptLabel: string, topic?: string, prompt?: string) => {
      handlePipeline(promptType, promptLabel, prompt ?? "", {
        publicationYearFrom: yearFilterRef.current.from,
        publicationYearTo: yearFilterRef.current.to,
        topic: topic || undefined,
      });
    },
    [handlePipeline],
  );

  useEffect(
    () => () => {
      for (const timerId of undoToastCleanupTimersRef.current.values()) {
        window.clearTimeout(timerId);
      }
      undoToastCleanupTimersRef.current.clear();
      for (const toastId of undoToastIdsRef.current) {
        toast.dismiss(toastId);
      }
      undoToastIdsRef.current.clear();
    },
    [],
  );

  // Navigate to another entity (from RightPanel or entity click in output)
  const handleEntitySelect = useCallback(
    (e: React.MouseEvent, target: EntityRef) => {
      const isModifiedClick = e.ctrlKey || e.metaKey || e.button === 1;
      if (!isModifiedClick) {
        // If the trail is empty (e.g. fresh tab from ctrl+click), seed it with
        // the current entity so the breadcrumb shows where the user came from.
        if (trail.length === 0 && entity) {
          pushBreadcrumb(entity);
        }
        pushBreadcrumb(target);
      }
    },
    [trail, entity],
  );

  const hasHistory = turns.length > 0;
  const allTurnText = turns.map((turn) => turn.text).filter(Boolean).join("\n");

  const handleDeleteTurn = useCallback(
    (turnId: string) => {
      const turnIndex = turns.findIndex((turn) => turn.id === turnId);
      if (turnIndex === -1) return;
      const deletedTurn = turns[turnIndex];
      const insertAfterId = turnIndex > 0 ? turns[turnIndex - 1].id : null;
      const deletionEntityKey = activeEntityKeyRef.current;
      removeTurn(turnId);

      const toastId = toast(
        (toastHandle) => (
          <div className="entity-delete-toast">
            <span className="entity-delete-toast__message">{t('outputbox.responseDeleted')}</span>
            <button
              type="button"
              className="btn btn--sm entity-delete-toast__undo"
              onClick={() => {
                const cleanupTimer = undoToastCleanupTimersRef.current.get(toastHandle.id);
                if (cleanupTimer !== undefined) {
                  window.clearTimeout(cleanupTimer);
                  undoToastCleanupTimersRef.current.delete(toastHandle.id);
                }
                if (activeEntityKeyRef.current !== deletionEntityKey) {
                  undoToastIdsRef.current.delete(toastHandle.id);
                  toast.dismiss(toastHandle.id);
                  return;
                }
                restoreTurn(deletedTurn, insertAfterId);
                undoToastIdsRef.current.delete(toastHandle.id);
                toast.dismiss(toastHandle.id);
              }}
              aria-label={t('outputbox.undoDelete')}
            >
              {t('outputbox.undoDelete')}
            </button>
          </div>
        ),
        { duration: 6000, className: "entity-delete-toast-wrapper" },
      );
      undoToastIdsRef.current.add(toastId);
      const cleanupTimer = window.setTimeout(() => {
        undoToastIdsRef.current.delete(toastId);
        undoToastCleanupTimersRef.current.delete(toastId);
      }, 6500);
      undoToastCleanupTimersRef.current.set(toastId, cleanupTimer);
    },
    [turns, removeTurn, restoreTurn, t],
  );

  // After generation completes, find which known entities are mentioned anywhere in the
  // response history. Matches against the ranked context entities used by the LLM pipeline.
  useEffect(() => {
    if (isGenerating || !allTurnText || !entity) {
      if (!allTurnText) setMentionedEntities([]);
      return;
    }

    let cancelled = false;
    fetchHighlights(entity)
      .then((highlights) => {
        if (cancelled) return;

        const seen = new Set<string>();
        const found: EntityRef[] = [];
        const textLower = allTurnText.toLowerCase();

        const tryAdd = (highlightId: string, highlightType: EntityRef["type"], name: string) => {
          const trimmed = name.trim();
          if (trimmed.length < 3) return;
          const key = `${highlightType}:${highlightId}`;
          if (seen.has(key)) return;
          if (!textLower.includes(trimmed.toLowerCase())) return;
          found.push({ id: highlightId, type: highlightType, label: trimmed });
          seen.add(key);
        };

        for (const person of highlights.people) {
          tryAdd(person.author_id, "person", person.name);
        }
        for (const organization of highlights.organizations) {
          tryAdd(organization.organization_id, "organization", organization.name);
        }
        setMentionedEntities(found);
      })
      .catch((err) => {
        setMentionedEntities([]);
        if (import.meta.env.DEV) {
          console.debug("[fetchHighlights] failed", err);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [allTurnText, isGenerating, entity]);

  if (notFound) return <NotFound />;

  const entityTypeLabel = entity?.type === "organization"
    ? t("rightPanel.entityTypeOrganization")
    : t("rightPanel.entityTypePerson");

  return (
    <div className="entity-page">
      <Header right={<SearchBar />} />

      <div className="entity-content">
        <div className="entity-main-column">
          <div className="entity-breadcrumb-bar">
            <BreadcrumbTrail currentEntity={entity} />
          </div>

          <div className={`entity-main ${!hasHistory ? "entity-main--centered" : ""}`}>
          {!hasHistory && entity && (
            <div className="entity-hero">
              <span className="entity-hero-type">{entityTypeLabel}</span>
              <h1 className="entity-hero-name">{entity.label}</h1>
              <p className="entity-hero-description">
                {t("entity.description")}
              </p>
            </div>
          )}

          {isExternalEntity && (
            <div className="external-entity-notice" role="note">
              <strong>{t("entity.externalNoticeTitle")}</strong>{" "}
              {isExternalOrg ? t("entity.externalNoticeBodyOrg") : t("entity.externalNoticeBody")}
            </div>
          )}
          {!hasHistory ? (
            <PromptTray
              entity={entity}
              onSelectPrompt={handlePromptWithFilter}
              isGenerating={isGenerating}
              variant="large"
              disabledReason={isExternalEntity ? t("entity.externalPromptsDisabled") : undefined}
            />
          ) : (
            <>
              <AiOutputHistory
                turns={turns}
                mentionedEntities={mentionedEntities}
                onEntityClick={handleEntitySelect}
                onDeleteTurn={handleDeleteTurn}
                onStop={handleStop}
                mobileStopInHeader={isMobile && !smallTrayOpen && isGenerating}
              />
              <div
                className={`prompt-tray-wrap ${smallTrayOpen ? "prompt-tray-wrap--open" : "prompt-tray-wrap--closed"}`}
              >
                <div className="prompt-tray-wrap-body" aria-hidden={!smallTrayOpen}>
                  <PromptTray
                    entity={entity}
                    onSelectPrompt={handlePromptWithFilter}
                    isGenerating={isGenerating}
                    variant="small"
                    onStop={handleStop}
                    disabledReason={isExternalEntity ? t("entity.externalPromptsDisabled") : undefined}
                  />
                </div>
                <button
                  type="button"
                  className={`btn btn--icon prompt-tray-wrap-toggle ${smallTrayOpen ? "prompt-tray-wrap-toggle--open" : "prompt-tray-wrap-toggle--closed"}`}
                  onClick={() => setSmallTrayOpen((open) => !open)}
                  aria-expanded={smallTrayOpen}
                  aria-label={smallTrayOpen ? "Hide prompts" : "Show prompts"}
                >
                  <IconChevronRight className="prompt-tray-wrap-toggle__icon" aria-hidden />
                </button>
              </div>
            </>
          )}
          </div>
          <CopyrightFooter />
        </div>

        <SlidingPanel isOpen={panelOpen} onToggle={() => setPanelOpen((prev) => !prev)}>
          <RightPanel
            selectedEntity={entity}
            onEntitySelect={handleEntitySelect}
            onPublicationYearFilterChange={handleYearFilterChange}
          />
        </SlidingPanel>
      </div>
    </div>
  );
};

export default Entity;
