// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from 'react-i18next';
import { useDemoMode, useHarvesting } from '../../services/appConfig';
import './DemoBanner.css';

export function DemoBanner() {
  const { t } = useTranslation();
  const demoMode = useDemoMode();
  const harvesting = useHarvesting();
  // The harvest notice outranks the demo notice: while the graph is being
  // rebuilt, "data may be incomplete" is the one thing every visitor must see.
  if (harvesting) {
    return (
      <div className="demo-banner demo-banner--harvesting" role="note" aria-label="Maintenance notice">
        {t('demoBanner.harvesting')}
      </div>
    );
  }
  if (!demoMode) return null;
  return (
    <div className="demo-banner" role="note" aria-label="Demo notice">
      {t('demoBanner.message')}
    </div>
  );
}
