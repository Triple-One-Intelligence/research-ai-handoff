// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  getDebugPanelEnabled,
  onDebugPanelChanged,
  setDebugPanelEnabled,
} from '../../services/debugPanelEnabled';
import './ThinkingToggle.css';

/** Header switch (default off) that shows the per-answer retrieval debug panel.
 *  Reuses the thinking-toggle styling so the two switches read as one family. */
export function DebugToggle() {
  const { t } = useTranslation();
  const [enabled, setEnabled] = useState<boolean>(getDebugPanelEnabled());

  useEffect(() => onDebugPanelChanged(setEnabled), []);

  return (
    <label className="thinking-toggle" title={t('debugToggle.hint')}>
      <input
        type="checkbox"
        className="thinking-toggle__input"
        checked={enabled}
        onChange={(e) => setDebugPanelEnabled(e.target.checked)}
        aria-label={t('debugToggle.label')}
      />
      <span className="thinking-toggle__track" aria-hidden>
        <span className="thinking-toggle__thumb" />
      </span>
      <span className="thinking-toggle__text">{t('debugToggle.label')}</span>
    </label>
  );
}
