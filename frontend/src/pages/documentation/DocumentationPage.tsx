// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useMemo } from "react";
import ReactMarkdown from "react-markdown";
import { Link, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { IconChevronLeft } from "../../assets/icons";
import { CopyrightFooter } from "../../components/footer/CopyrightFooter";
import { Header } from "../../components/header/Header";
import SearchBar from "../../components/searchbar/SearchBar";
import "../../components/breadcrumb/BreadcrumbTrail.css";
import docEn from "./how-it-works.en.md?raw";
import docNl from "./how-it-works.nl.md?raw";
import "./DocumentationPage.css";

/**
 * Standalone documentation view: localized markdown rendered for end users.
 */
const DocumentationPage = () => {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const body = useMemo(() => {
    const lang = i18n.language?.toLowerCase() ?? "en";
    return lang.startsWith("nl") ? docNl : docEn;
  }, [i18n.language]);

  return (
    <div className="documentation-page">
      <Header right={<SearchBar />} />
      <div className="entity-breadcrumb-bar">
        <nav aria-label={t("documentation.navAriaLabel")}>
          <button
            type="button"
            className="btn btn--sm documentation-page__back"
            onClick={() => navigate(-1)}
          >
            <span className="btn__icon" aria-hidden>
              <IconChevronLeft />
            </span>
            {t("documentation.goBack")}
          </button>
        </nav>
      </div>
      <main className="documentation-page__main">
        <article className="documentation-page__article">
          <ReactMarkdown
            urlTransform={(url) => (url.startsWith("https://") ? url : "")}
            components={{
              a: ({ href, children, ...props }) =>
                href?.startsWith("/") ? (
                  <Link to={href} {...props}>
                    {children}
                  </Link>
                ) : (
                  <a href={href} target="_blank" rel="noopener noreferrer" {...props}>
                    {children}
                  </a>
                ),
            }}
          >
            {body}
          </ReactMarkdown>
        </article>
      </main>
      <CopyrightFooter />
    </div>
  );
};

export default DocumentationPage;
