// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from 'react-i18next';
import './LanguageButtons.css';

export function LanguageButtons ({
}) {
    const { i18n } = useTranslation();
    const language = i18n.language as 'en' | 'nl';
    const changeLanguage = (lng: 'en' | 'nl') => 
    {
        i18n.changeLanguage(lng);
    };

    return (
        <div className="language-buttons">
            <button className={`lang-btn ${language === 'nl' ? 'active' : ''}`} onClick={() => changeLanguage('nl')}>
                NL
            </button>
            <button className={`lang-btn ${language === 'en' ? 'active' : ''}`} onClick={() => changeLanguage('en')}>
                EN
            </button>
        </div>
        );
    }