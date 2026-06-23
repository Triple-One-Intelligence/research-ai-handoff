// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";
import { IconHelpCircle } from "../../assets/icons";

/** Link to the end-user documentation (`/docs`). */
export function DocsSiteLink() {
  const { t } = useTranslation();
  const { pathname } = useLocation();

  if (pathname === "/docs") {
    return null;
  }

  return (
    <Link to="/docs" className="btn btn--sm">
      <span className="btn__icon" aria-hidden>
        <IconHelpCircle />
      </span>
      {t("header.docsLink")}
    </Link>
  );
}
