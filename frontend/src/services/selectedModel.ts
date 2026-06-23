// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

const STORAGE_KEY = 'preferred_model';
const CHANGE_EVENT = 'model-changed';

export function getSelectedModel(): string | null {
  return localStorage.getItem(STORAGE_KEY);
}

export function setSelectedModel(model: string): void {
  localStorage.setItem(STORAGE_KEY, model);
  window.dispatchEvent(new CustomEvent(CHANGE_EVENT, { detail: model }));
}

export function onModelChanged(cb: (model: string) => void): () => void {
  const handler = (e: Event) => cb((e as CustomEvent<string>).detail);
  window.addEventListener(CHANGE_EVENT, handler);
  return () => window.removeEventListener(CHANGE_EVENT, handler);
}
