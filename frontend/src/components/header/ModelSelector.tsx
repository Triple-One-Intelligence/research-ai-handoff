// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { fetchModels, type ModelOption } from '../../api';
import {
  getSelectedModel,
  onModelChanged,
  setSelectedModel,
} from '../../services/selectedModel';
import { setThinkingEnabled } from '../../services/thinkingEnabled';
import { SelectControl } from '../common/SelectControl';
import './ModelSelector.css';

/** Picking a model that can reason switches thinking on. Together with the
 *  ThinkingToggle forcing it off for non-thinking models, the switch tracks
 *  the model's capability by default while staying manually overridable. */
function syncThinkingToModel(id: string, list: ModelOption[]): void {
  const model = list.find((m) => m.id === id);
  if (model && model.supports_thinking !== false) setThinkingEnabled(true);
}

/** Human-readable name for an Ollama model id: "gemma4:26b" → "Gemma 4 26B",
 *  "command-r7b:latest" → "Command-R7B". Unknown shapes fall back to the raw id. */
function friendlyModelName(id: string): string {
  const [base, tag] = id.split(':');
  const size = tag && tag !== 'latest' ? ` ${tag.toUpperCase()}` : '';
  const name = base
    .replace(/gemma(\d+)/i, 'Gemma $1')
    .replace(/command-r/i, 'Command-R')
    .replace(/qwen(\d+)/i, 'Qwen $1');
  return `${name}${size}`;
}

export function ModelSelector() {
  const { t } = useTranslation();
  const [models, setModels] = useState<ModelOption[]>([]);
  const [selected, setSelected] = useState<string>(getSelectedModel() ?? '');

  useEffect(() => {
    fetchModels()
      .then((list) => {
        setModels(list);
        if (list.length === 0) return;
        const stored = getSelectedModel();
        // A stored preference naming a model the server no longer offers would make
        // every prompt fail (Ollama 404s on unknown models) — drop it and fall back
        // to the product default (gemma4), then the first offered model.
        if (!stored || !list.some((m) => m.id === stored)) {
          const preferred = list.find((m) => m.id.startsWith('gemma4')) ?? list[0];
          setSelectedModel(preferred.id);
          setSelected(preferred.id);
          // Deliberately NOT syncing thinking here: the product default (Gemma)
          // should start with thinking OFF. A manual model switch below still
          // auto-enables it for reasoning models the tester picks on purpose.
        }
      })
      .catch(() => {/* silently ignore — model selection degrades to server default */});
  }, []);

  useEffect(() => {
    return onModelChanged((model) => setSelected(model));
  }, []);

  if (models.length === 0) {
    return (
      <span className="model-selector-loading" aria-label={t('modelSelector.loading')}>
        {t('modelSelector.loading')}
      </span>
    );
  }

  const badgeText = (m: ModelOption): string | undefined => {
    if (m.generation === 'new') return t('modelSelector.badgeNew');
    if (m.generation === 'old') return t('modelSelector.badgeOld');
    return undefined;
  };

  const selectedOption = models.find((m) => m.id === selected);
  const triggerLabel = selectedOption ? friendlyModelName(selectedOption.id) : t('modelSelector.label');

  return (
    <div className="model-selector">
      <SelectControl
        detached
        floating
        fullWidth={false}
        summaryLabel={triggerLabel}
        value={selected}
        onChange={(e) => {
          setSelectedModel(e.target.value);
          setSelected(e.target.value);
          syncThinkingToModel(e.target.value, models);
        }}
        id="app-model"
        name="app-model"
        aria-label={t('modelSelector.label')}
      >
        {models.map((m) => (
          // data-short renders as the highlighted code badge in the dropdown panel
          // (same affordance the sort pickers use), marking model lineage New/Old.
          <option key={m.id} value={m.id} data-short={badgeText(m)}>
            {friendlyModelName(m.id)}
          </option>
        ))}
      </SelectControl>
    </div>
  );
}
