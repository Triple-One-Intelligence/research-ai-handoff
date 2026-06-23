// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { CopyrightFooter } from "../../components/footer/CopyrightFooter";
import { Header } from "../../components/header/Header";
import SearchBar from "../../components/searchbar/SearchBar";
import { useDocumentTitle } from "../../hooks/useDocumentTitle";
import "../../components/breadcrumb/BreadcrumbTrail.css";
import "./Home.css";

/**
 * Landing page centered around entity search and navigation into detail pages.
 */
const Home = () => {
  useDocumentTitle();
  return (
    <div className="home-container">
      <Header />
      <div className="entity-breadcrumb-bar" aria-hidden />
      <main className="home-main home-main--centered">
        <div className="home-search-wrapper">
          <SearchBar />
        </div>
      </main>
      <CopyrightFooter />
    </div>
  );
};

export default Home;
