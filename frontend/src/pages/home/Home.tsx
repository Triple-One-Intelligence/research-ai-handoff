// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { Header } from "../../components/header/Header";
import SearchBar from "../../components/searchbar/SearchBar";
import "./Home.css";

/**
 * Landing page centered around entity search and navigation into detail pages.
 */
const Home = () => {
  return (
    <div className="home-container">
      <Header />
      <main className="home-main home-main--centered">
        <div className="home-search-wrapper">
          <SearchBar />
        </div>
      </main>
    </div>
  );
};

export default Home;
