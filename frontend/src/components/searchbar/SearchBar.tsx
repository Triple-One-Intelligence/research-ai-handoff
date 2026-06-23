// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useState, useEffect, useRef, useCallback } from "react";
import { useTranslation } from "react-i18next";
import type { EntityRef } from "../../types/types";
import { searchEntities } from "../../api";
import { IconOrganization, IconPerson, IconSearch } from "../../assets/icons";
import ExpandableTruncatedText from "../common/ExpandableTruncatedText";
import "./SearchBar.css";
import { Link, useNavigate } from 'react-router';
import { resetBreadcrumb, pushBreadcrumb } from "../../hooks/useBreadcrumb";
import { useIsMobile } from "../../hooks/useMediaQuery";



/**
 * Entity search input with debounced autocomplete, keyboard navigation, and selection routing.
 */
const SearchBar = () => {
  const { t } = useTranslation();
  // Narrow viewports use a short placeholder so the hint stays readable in the field.
  const isMobile = useIsMobile();
  const [query, setQuery] = useState("");
  const [suggestions, setSuggestions] = useState<EntityRef[]>([]);
  const [loading, setLoading] = useState(false);
  const [showDropdown, setShowDropdown] = useState(false);
  const [highlightedSuggestionIndex, setHighlightedSuggestionIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  /** Wraps both the listbox and the empty-state panel so outside-click and positioning stay correct. */
  const suggestionsPanelRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Guards against out-of-order responses (fast typing) and identical refetches
  // (trailing spaces), which made results jump around between keystrokes.
  const fetchSeqRef = useRef(0);
  const lastQueryRef = useRef("");
  const navigate = useNavigate();

  // True when the listbox or the empty-state card should be visible (excludes loading-only gaps).
  const suggestionPanelOpen =
    showDropdown &&
    (suggestions.length > 0 ||
      (query.trim().length >= 2 && !loading && suggestions.length === 0));

  const fetchSuggestions = useCallback(async (searchQuery: string) => {
    // Whitespace differences ("hooft" vs "hooft ") are the same search.
    const normalized = searchQuery.trim().replace(/\s+/g, " ");
    if (normalized.length < 2) {
      lastQueryRef.current = "";
      setSuggestions([]);
      setShowDropdown(false);
      return;
    }
    if (normalized === lastQueryRef.current) return;
    lastQueryRef.current = normalized;

    const seq = ++fetchSeqRef.current;
    setLoading(true);
    try {
      const results = await searchEntities(normalized);
      // A newer keystroke superseded this request — drop the stale response so
      // results never flick back to an older query's hits.
      if (seq !== fetchSeqRef.current) return;
      setSuggestions(results);
      // Keep the panel open on zero hits so the empty state (hint to broaden the query) is visible.
      setShowDropdown(true);
    } catch {
      if (seq !== fetchSeqRef.current) return;
      setSuggestions([]);
      setShowDropdown(false);
    } finally {
      if (seq === fetchSeqRef.current) setLoading(false);
    }
  }, []);

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value;
    setQuery(value);
    setHighlightedSuggestionIndex(-1);

    if (debounceRef.current) {
      clearTimeout(debounceRef.current);
    }

    debounceRef.current = setTimeout(() => {
      fetchSuggestions(value);
    }, 300);
  };

  const handleSelect = (entity: EntityRef, e?: React.MouseEvent) => {
    // Only handle navigation if this selection was done via keyboard or using the mouse to open in this tab (no ctrl click)
    if (!e || !(e.ctrlKey || e.metaKey || e.button === 1)) {
      setQuery("");
      // Keep the input visually empty after selection because the chosen
      // entity is rendered below as a dedicated chip-like row.
      setSuggestions([]);
      setShowDropdown(false);
      setHighlightedSuggestionIndex(-1);
      resetBreadcrumb();
      pushBreadcrumb(entity);
      if (!e) navigate(`/${entity.type}/${entity.id}`);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape" && suggestionPanelOpen) {
      setShowDropdown(false);
      setHighlightedSuggestionIndex(-1);
      return;
    }
    if (!suggestionPanelOpen || suggestions.length === 0) return;

    switch (e.key) {
      case "ArrowDown":
        e.preventDefault();
        setHighlightedSuggestionIndex((prev) =>
          prev < suggestions.length - 1 ? prev + 1 : prev,
        );
        break;
      case "ArrowUp":
        e.preventDefault();
        setHighlightedSuggestionIndex((prev) => (prev > 0 ? prev - 1 : -1));
        break;
      case "Enter":
        e.preventDefault();
        if (highlightedSuggestionIndex >= 0 && highlightedSuggestionIndex < suggestions.length) {
          handleSelect(suggestions[highlightedSuggestionIndex]);
        }
        break;
      default:
        break;
    }
  };

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      const t = event.target as Node;
      if (
        inputRef.current &&
        !inputRef.current.contains(t) &&
        suggestionsPanelRef.current &&
        !suggestionsPanelRef.current.contains(t)
      ) {
        setShowDropdown(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    return () => {
      if (debounceRef.current) {
        clearTimeout(debounceRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (highlightedSuggestionIndex >= 0 && listRef.current) {
      const activeElement = listRef.current.children[
        highlightedSuggestionIndex
      ] as HTMLElement;
      if (activeElement) {
        activeElement.scrollIntoView({ block: "nearest" });
      }
    }
  }, [highlightedSuggestionIndex]);

  const renderEntityIcon = (type: EntityRef["type"]) =>
    type === "person" ? (
      <IconPerson className="entity-type-icon" />
    ) : (
      <IconOrganization className="entity-type-icon" />
    );

  return (
    <div className="entity-search-bar">
      <label className="search-label" htmlFor="entity-search">
        {t("searchbar.label")}
      </label>

      <div className="search-input-container">
        <IconSearch className="search-icon" />
        <input
          ref={inputRef}
          id="entity-search"
          type="text"
          value={query}
          onChange={handleInputChange}
          onKeyDown={handleKeyDown}
          onFocus={() => {
            if (query.trim().length >= 2) {
              void fetchSuggestions(query);
            }
          }}
          placeholder={
            isMobile ? t("searchbar.placeholderShort") : t("searchbar.placeholder")
          }
          className="field-input search-input"
          role="combobox"
          aria-expanded={suggestionPanelOpen}
          aria-haspopup="listbox"
          aria-controls={
            suggestionPanelOpen ? "search-suggestions-panel" : undefined
          }
          aria-activedescendant={
            highlightedSuggestionIndex >= 0 ? `suggestion-${highlightedSuggestionIndex}` : undefined
          }
          autoComplete="off"
        />
        {loading && (
          <span
            className="search-spinner"
            aria-label={t("searchbar.loading")}
          />
        )}
      </div>

      {suggestionPanelOpen && (
        <div
          ref={suggestionsPanelRef}
          id="search-suggestions-panel"
          className="search-suggestions-panel"
        >
          {suggestions.length > 0 ? (
            <ul
              ref={listRef}
              id="search-suggestions"
              className="suggestions-dropdown"
              role="listbox"
              aria-label={t("searchbar.searchSuggestions")}
            >
              {suggestions.map((suggestion, index) => (
                <li
                  key={`${suggestion.type}:${suggestion.id}`}
                  className={`suggestion-item ${index === highlightedSuggestionIndex ? "active" : ""}`}
                  onMouseEnter={() => setHighlightedSuggestionIndex(index)}
                >
                  <Link
                    id={`suggestion-${index}`}
                    role="option"
                    aria-selected={index === highlightedSuggestionIndex}
                    to={`/${suggestion.type}/${suggestion.id}`}
                    onClick={(e) => handleSelect(suggestion, e)}
                  >
                    <span className={`entity-type-badge ${suggestion.type}`}>
                      {renderEntityIcon(suggestion.type)}
                    </span>
                    <div className="suggestion-content">
                      <ExpandableTruncatedText
                        className="suggestion-label"
                        text={suggestion.label}
                        lines={2}
                        expandLabel={t("searchbar.showFullName")}
                        collapseLabel={t("searchbar.hideFullName")}
                      />
                      {suggestion.extra && (
                        <ExpandableTruncatedText
                          className="suggestion-extra"
                          text={suggestion.extra}
                          lines={2}
                          expandLabel={t("searchbar.showFullName")}
                          collapseLabel={t("searchbar.hideFullName")}
                        />
                      )}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div
              className="no-results"
              role="status"
              aria-live="polite"
            >
              <div className="no-results-title">{t("searchbar.noResults")}</div>
              <div className="no-results-hint">{t("searchbar.noResultsHint")}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default SearchBar;
