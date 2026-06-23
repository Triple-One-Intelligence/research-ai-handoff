// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useSyncExternalStore } from "react";
import type { EntityRef } from "../types/types";

// Module-level store — survives React Router navigations within the SPA.
let trail: EntityRef[] = [];
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getSnapshot(): EntityRef[] {
  return trail;
}

/** Persist the current trail into the active history entry. */
function syncToHistory() {
  const state = window.history.state ?? {};
  window.history.replaceState({ ...state, __breadcrumb: trail }, "");
}

/**
 * Adds an entity to the navigation trail before route navigation.
 * If the entity already exists, the trail is truncated back to that position.
 */
export function pushBreadcrumb(entity: EntityRef) {
  const existing = trail.findIndex(
    (e) => e.id === entity.id && e.type === entity.type,
  );
  if (existing >= 0) {
    trail = trail.slice(0, existing + 1);
  } else {
    trail = [...trail, entity];
  }
  emit();
  // Defer so React Router's navigate() (called right after this) creates the
  // new history entry first — then we save the trail into that entry.
  queueMicrotask(syncToHistory);
}

/**
 * Truncates the trail so the entity at `index` becomes the last breadcrumb.
 * Call this before navigating to that breadcrumb target.
 */
export function truncateBreadcrumb(index: number) {
  trail = trail.slice(0, index + 1);
  emit();
  queueMicrotask(syncToHistory);
}

/** Clears the full breadcrumb trail for a fresh navigation flow. */
export function resetBreadcrumb() {
  trail = [];
  emit();
  queueMicrotask(syncToHistory);
}

/** Reads the breadcrumb trail with external-store reactivity. */
export function useBreadcrumb(): EntityRef[] {
  return useSyncExternalStore(subscribe, getSnapshot);
}

// --- Browser history sync ---

// Restore from the current history entry on module load (handles page refresh).
const initialState = (window.history.state as Record<string, unknown> | null)
  ?.__breadcrumb;
if (Array.isArray(initialState)) {
  trail = initialState.filter(Boolean);
}

// Restore trail on browser back / forward navigation.
window.addEventListener("popstate", (e: PopStateEvent) => {
  const saved = (e.state as Record<string, unknown> | null)?.__breadcrumb;
  trail = Array.isArray(saved) ? saved.filter(Boolean) : [];
  emit();
});
