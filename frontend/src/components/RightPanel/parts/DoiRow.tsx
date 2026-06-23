// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import toast from "react-hot-toast";
import { IconCopy, IconExternalLink } from "../../../assets/icons";
import { isRealDoi } from "../../../services/doi";

/**
 * DOI row with copy/open actions and short-lived copied feedback state.
 */
function DoiRow({ doi }: { doi: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const linkable = isRealDoi(doi);
  const href = `https://doi.org/${doi}`;

  useEffect(() => {
    if (!copied) return;
    const id = window.setTimeout(() => setCopied(false), 2000);
    return () => window.clearTimeout(id);
  }, [copied]);

  const handleCopy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(doi);
      setCopied(true);
    } catch {
      toast.error(t("errors.copyFailed"));
    }
  }, [doi, t]);

  return (
    <div className="doi-row">
      {linkable ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="version-doi"
        >
          {doi}
        </a>
      ) : (
        <span className="version-doi">{doi}</span>
      )}
      <div className="doi-actions">
        <button
          type="button"
          className="btn btn--icon"
          onClick={handleCopy}
          aria-label={t("rightPanel.copyDoi")}
          title={t("rightPanel.copyDoi")}
        >
          <IconCopy />
        </button>
        {linkable && (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn--icon"
            aria-label={t("rightPanel.openDoiNewTab")}
            title={t("rightPanel.openDoiNewTab")}
          >
            <IconExternalLink />
          </a>
        )}
      </div>
      {copied ? (
        <span className="doi-copied" role="status">
          {t("rightPanel.doiCopied")}
        </span>
      ) : null}
    </div>
  );
}

export default DoiRow;
