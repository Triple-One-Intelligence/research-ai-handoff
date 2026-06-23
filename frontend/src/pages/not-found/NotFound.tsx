// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { CopyrightFooter } from "../../components/footer/CopyrightFooter";
import { Header } from "../../components/header/Header";
import { IconHome } from "../../assets/icons";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import "./NotFound.css";

const NotFound = () => {
  useDocumentTitle();
  const { t } = useTranslation();

  return (
    <div className="not-found-container">
      <Header />
      <main className="not-found-main">
        <div className="not-found-card">
          <p className="not-found-code">404</p>
          <h1 className="not-found-title">{t("notFound.title")}</h1>
          <p className="not-found-description">{t("notFound.description")}</p>
          <Link to="/" className="btn btn--sm not-found-home-btn">
            <span className="btn__icon" aria-hidden>
              <IconHome />
            </span>
            {t("notFound.homeButton")}
          </Link>
        </div>
      </main>
      <CopyrightFooter />
    </div>
  );
};

export default NotFound;
