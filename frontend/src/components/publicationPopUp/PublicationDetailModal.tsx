// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchPublicationDetails } from "../../api";
import type { PublicationDetails } from "../../types/types";
import DoiRow from "../RightPanel/parts/DoiRow";
import { IconClose } from "../../assets/icons";
import "./PublicationDetailModal.css";

interface PublicationDetailModalProps {
  doi: string;
  onClose: () => void;
}

function PublicationDetailModal({ doi, onClose }: PublicationDetailModalProps) {
  const { t } = useTranslation();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [details, setDetails] = useState<PublicationDetails | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog) {
      dialog.showModal();
      dialog.focus();
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(false);
    fetchPublicationDetails(doi)
      .then((data) => {
        if (!cancelled) {
          setDetails(data);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError(true);
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [doi]);

  const handleBackdropClick = (e: React.MouseEvent<HTMLDialogElement>) => {
    e.stopPropagation();
    if (e.target === dialogRef.current) onClose();
  };

  const meta = details
    ? [details.year, details.category].filter(Boolean).join(" · ")
    : null;

  return (
    <dialog
      ref={dialogRef}
      className="pub-detail-dialog"
      tabIndex={-1}
      onClick={handleBackdropClick}
      onClose={onClose}
    >
      <div className="pub-detail-content">
        <button
          type="button"
          className="btn btn--icon pub-detail-close"
          onClick={onClose}
          aria-label={t("publication.close")}
        >
          <IconClose />
        </button>

        {loading && (
          <p className="pub-detail-status">{t("publication.loading")}</p>
        )}
        {error && (
          <p className="pub-detail-status pub-detail-status--error">
            {t("publication.error")}
          </p>
        )}

        {!loading && !error && details && (
          <>
            <h2 className="pub-detail-title">
              {details.title ?? details.doi}
            </h2>

            {meta && <p className="pub-detail-meta">{meta}</p>}

            {details.authors.length > 0 && (
              <div className="pub-detail-section">
                <span className="pub-detail-label">
                  {t("publication.authors")}
                </span>
                <p className="pub-detail-authors">
                  {details.authors.join(", ")}
                </p>
              </div>
            )}

            {details.abstract && (
              <div className="pub-detail-section">
                <span className="pub-detail-label">
                  {t("publication.abstract")}
                </span>
                <p className="pub-detail-abstract">{details.abstract}</p>
              </div>
            )}

            <div className="pub-detail-section">
              <span className="pub-detail-label">{t("publication.doi")}</span>
              <DoiRow doi={details.doi} />
            </div>
          </>
        )}
      </div>
    </dialog>
  );
}

export default PublicationDetailModal;
