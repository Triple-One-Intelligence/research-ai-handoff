// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from "react-i18next";
import { SelectControl } from "../common/SelectControl";

const LANGUAGES = [
  { code: "en", label: "English", short: "EN" },
  { code: "nl", label: "Nederlands", short: "NL" },
] as const;

export function LanguageButtons() {
  const { i18n } = useTranslation();
  const language = i18n.language as "en" | "nl";
  const current = LANGUAGES.find((lng) => lng.code === language) ?? LANGUAGES[0];

  return (
    <SelectControl
      detached
      floating
      fullWidth={false}
      summaryLabel={current.short}
      value={language}
      onChange={(e) => i18n.changeLanguage(e.target.value)}
      id="app-language"
      name="app-language"
      aria-label={current.label}
    >
      {LANGUAGES.map((lng) => (
        <option key={lng.code} value={lng.code} data-short={lng.short}>
          {lng.label}
        </option>
      ))}
    </SelectControl>
  );
}
