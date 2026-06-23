// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

const STORAGE_KEY = 'thinking_enabled';
const CHANGE_EVENT = 'thinking-changed';

export function getThinkingEnabled(): boolean {
  // Default OFF: thinking costs latency and Gemma (the product default) answers
  // grounded questions fine without it. Testers can flip the header toggle on.
  return localStorage.getItem(STORAGE_KEY) === '1';
}

export function setThinkingEnabled(enabled: boolean): void {
  localStorage.setItem(STORAGE_KEY, enabled ? '1' : '0');
  window.dispatchEvent(new CustomEvent(CHANGE_EVENT, { detail: enabled }));
}

export function onThinkingChanged(cb: (enabled: boolean) => void): () => void {
  const handler = (e: Event) => cb((e as CustomEvent<boolean>).detail);
  window.addEventListener(CHANGE_EVENT, handler);
  return () => window.removeEventListener(CHANGE_EVENT, handler);
}
