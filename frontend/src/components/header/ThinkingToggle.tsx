// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { fetchModels, type ModelOption } from '../../api';
import { getSelectedModel, onModelChanged } from '../../services/selectedModel';
import { getThinkingEnabled, onThinkingChanged, setThinkingEnabled } from '../../services/thinkingEnabled';
import './ThinkingToggle.css';

/** Header switch (default off) that asks reasoning models to stream their chain-of-thought.
 *  Grayed out (and forced off) when the selected model does not support thinking. */
export function ThinkingToggle() {
  const { t } = useTranslation();
  const [enabled, setEnabled] = useState<boolean>(getThinkingEnabled());
  const [models, setModels] = useState<ModelOption[]>([]);
  const [selectedModel, setSelected] = useState<string | null>(getSelectedModel());

  useEffect(() => onThinkingChanged(setEnabled), []);
  useEffect(() => onModelChanged((m) => setSelected(m)), []);
  useEffect(() => {
    fetchModels()
      .then(setModels)
      .catch(() => {/* unknown capability — leave the toggle usable */});
  }, []);

  const current = models.find((m) => m.id === selectedModel);
  // Unknown model (list not loaded / server default) keeps the toggle usable.
  const supported = current ? current.supports_thinking !== false : true;

  // A non-thinking model ignores the flag at best; never send it.
  useEffect(() => {
    if (!supported && getThinkingEnabled()) setThinkingEnabled(false);
  }, [supported]);

  return (
    <label
      className={supported ? 'thinking-toggle' : 'thinking-toggle thinking-toggle--disabled'}
      title={supported ? t('thinkingToggle.hint') : t('thinkingToggle.unsupported')}
    >
      <input
        type="checkbox"
        className="thinking-toggle__input"
        checked={enabled && supported}
        disabled={!supported}
        onChange={(e) => setThinkingEnabled(e.target.checked)}
        aria-label={t('thinkingToggle.label')}
      />
      <span className="thinking-toggle__track" aria-hidden>
        <span className="thinking-toggle__thumb" />
      </span>
      <span className="thinking-toggle__text">{t('thinkingToggle.label')}</span>
    </label>
  );
}
