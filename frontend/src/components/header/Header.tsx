// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useDemoMode } from "../../services/appConfig";
import { DocsSiteLink } from "../docs-site-link/DocsSiteLink";
import { LanguageButtons } from "./LanguageButtons";
import { ModelSelector } from "./ModelSelector";
import { DebugToggle } from "./DebugToggle";
import { ThinkingToggle } from "./ThinkingToggle";
import "./Header.css";

interface HeaderProps {
  /** Content rendered after the logo (e.g. breadcrumb trail). */
  children?: ReactNode;
  /** Extra controls rendered before the language buttons (e.g. search bar). */
  right?: ReactNode;
}

export function Header({ children, right }: HeaderProps) {
  const { t } = useTranslation();
  // Tester controls (thinking/debug switches, model picker) only exist on demo
  // deployments; regular installs run the server defaults without exposing them.
  const demoMode = useDemoMode();

  return (
    <div className="header-shell">
      <header className={`header${right != null ? " header--with-search" : ""}`}>
        <div className="header-left">
          <Link to="/" className="header-title">
            {t("header.title")}
          </Link>
        </div>
        {right != null ? <div className="header-center">{right}</div> : null}
        <div className="header-right">
          <DocsSiteLink />
          {demoMode ? (
            <>
              <ThinkingToggle />
              <DebugToggle />
              <ModelSelector />
            </>
          ) : null}
          <LanguageButtons />
        </div>
      </header>
      {children}
    </div>
  );
}
