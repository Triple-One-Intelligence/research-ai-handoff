// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useRef } from 'react';
import { AiOutputBox } from './AiOutputBox';
import DebugPanel from '../debug/DebugPanel';
import type { Turn } from '../../hooks/useStreamingResponse';
import type { EntityRef } from '../../types/types';
import './AiOutputHistory.css';

// VITE_DEBUG gates the per-turn retrieval debug panel. Computed once at module load:
// the flag never changes within a session, so there's no reason to read it per render.
const DEBUG_UI = Boolean(import.meta.env.VITE_DEBUG);

interface AiOutputHistoryProps {
  turns: Turn[];
  mentionedEntities: EntityRef[];
  onEntityClick: (entity: EntityRef) => void;
}

// When the user scrolls back within this many pixels of the bottom, we
// re-engage auto-scroll. Any scroll above this range disengages.
const RE_STICK_THRESHOLD = 16;

/**
 * Scroll-aware history view for generated turns.
 *
 * Keeps auto-scroll enabled while the user is near the bottom, but preserves
 * manual scroll position when the user intentionally scrolls up.
 */
export const AiOutputHistory: React.FC<AiOutputHistoryProps> = ({
  turns,
  mentionedEntities,
  onEntityClick,
}) => {
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);
  const isProgrammaticScrollRef = useRef(false);

  const scrollToBottom = (el: HTMLDivElement) => {
    isProgrammaticScrollRef.current = true;
    el.scrollTop = el.scrollHeight;
  };

  const handleScroll = () => {
    if (isProgrammaticScrollRef.current) {
      isProgrammaticScrollRef.current = false;
      return;
    }
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - (el.scrollTop + el.clientHeight);
    stickToBottomRef.current = distanceFromBottom <= RE_STICK_THRESHOLD;
  };

  // Auto-scroll on any text change in any turn — but only if the user is still
  // pinned to the bottom.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !stickToBottomRef.current) return;
    scrollToBottom(el);
  }, [turns]);

  // When a brand-new turn appears, force-scroll to it so the user sees the new
  // streaming block start even if they had scrolled up in the previous turn.
  const lastTurnId = turns[turns.length - 1]?.id;
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !lastTurnId) return;
    stickToBottomRef.current = true;
    scrollToBottom(el);
  }, [lastTurnId]);

  return (
    <div
      ref={scrollRef}
      className="ai-output-history"
      onScroll={handleScroll}
    >
      {turns.map((turn) => (
        <div key={turn.id} className="ai-output-turn">
          <AiOutputBox
            summaryText={turn.summaryText}
            text={turn.text}
            phase={turn.phase}
            isGenerating={turn.isStreaming}
            promptLabel={turn.promptLabel}
            errored={turn.errored}
            mentionedEntities={mentionedEntities}
            onEntityClick={onEntityClick}
          />
          {DEBUG_UI && turn.debug && <DebugPanel info={turn.debug} />}
        </div>
      ))}
    </div>
  );
};
