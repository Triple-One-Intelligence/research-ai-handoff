// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState, useEffect, useCallback, useRef } from "react";
import { useParams, useNavigate } from "react-router";
import { useStreamingResponse } from "../../hooks/useStreamingResponse";
import { AiOutputHistory } from "../../components/ai-output/AiOutputHistory";
import { RightPanel } from "../../components/RightPanel";
import { Header } from "../../components/header/Header";
import SearchBar from "../../components/searchbar/SearchBar";
import BreadcrumbTrail from "../../components/breadcrumb/BreadcrumbTrail";
import PromptTray from "../../components/prompts/PromptTray";
import SlidingPanel from "../../components/sliding-panel/SlidingPanel";
import type { EntityRef } from "../../types/types";
import { fetchHighlights } from "../../api";
import "./Entity.css";
import { useEntity } from "../../hooks/fetchEntity";
import { pushBreadcrumb } from "../../hooks/useBreadcrumb";

/**
 * Entity detail page coordinating prompt generation UI and connections side panel.
 * Per-turn debug panels are rendered by AiOutputHistory (VITE_DEBUG-gated there).
 */
const Entity = () => {
  const { type, id } = useParams();
  const navigate = useNavigate();
  const [panelOpen, setPanelOpen] = useState(true);
  const { entity } = useEntity(type, id);
  const { turns, isGenerating, handlePipeline, handleStop } = useStreamingResponse(entity);
  const [mentionedEntities, setMentionedEntities] = useState<EntityRef[]>([]);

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
    (promptType: string, promptLabel: string, prompt?: string) => {
      handlePipeline(promptType, promptLabel, prompt ?? "", {
        publicationYearFrom: yearFilterRef.current.from,
        publicationYearTo: yearFilterRef.current.to,
      });
    },
    [handlePipeline],
  );

  // Navigate to another entity (from RightPanel or entity click in output)
  const handleEntitySelect = useCallback(
    (target: EntityRef) => {
      pushBreadcrumb(target);
      navigate(`/${target.type}/${target.id}`);
    },
    [navigate],
  );

  const hasHistory = turns.length > 0;
  const allTurnText = turns.map((turn) => turn.text).filter(Boolean).join("\n");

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
      .catch(() => setMentionedEntities([]));

    return () => {
      cancelled = true;
    };
  }, [allTurnText, isGenerating, entity]);

  return (
    <div className="entity-page">
      <Header right={<SearchBar />}>
        <BreadcrumbTrail currentEntity={entity} />
      </Header>

      <div className="entity-content">
        <div className={`entity-main ${!hasHistory ? "entity-main--centered" : ""}`}>
          {!hasHistory ? (
            <PromptTray
              entity={entity}
              onSelectPrompt={handlePromptWithFilter}
              isGenerating={isGenerating}
              variant="large"
            />
          ) : (
            <>
              <AiOutputHistory
                turns={turns}
                mentionedEntities={mentionedEntities}
                onEntityClick={handleEntitySelect}
              />
              <PromptTray
                entity={entity}
                onSelectPrompt={handlePromptWithFilter}
                isGenerating={isGenerating}
                variant="small"
                onStop={handleStop}
              />
            </>
          )}
        </div>

        <SlidingPanel isOpen={panelOpen} onToggle={() => setPanelOpen((prev) => !prev)}>
          <RightPanel
            selectedEntity={entity}
            onEntitySelect={handleEntitySelect}
            mentionedEntities={mentionedEntities}
            hasResponse={hasHistory}
            onPublicationYearFilterChange={handleYearFilterChange}
          />
        </SlidingPanel>
      </div>
    </div>
  );
};

export default Entity;
