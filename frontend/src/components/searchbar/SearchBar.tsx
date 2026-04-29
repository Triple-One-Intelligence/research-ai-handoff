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
import { useNavigate } from 'react-router-dom';
import { resetBreadcrumb, pushBreadcrumb } from "../../hooks/useBreadcrumb";



/**
 * Entity search input with debounced autocomplete, keyboard navigation, and selection routing.
 */
const SearchBar = () => {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [suggestions, setSuggestions] = useState<EntityRef[]>([]);
  const [loading, setLoading] = useState(false);
  const [showDropdown, setShowDropdown] = useState(false);
  const [highlightedSuggestionIndex, setHighlightedSuggestionIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const dropdownRef = useRef<HTMLUListElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const navigate = useNavigate();

  const fetchSuggestions = useCallback(async (searchQuery: string) => {
    if (searchQuery.trim().length < 2) {
      setSuggestions([]);
      setShowDropdown(false);
      return;
    }

    setLoading(true);
    try {
      const results = await searchEntities(searchQuery);
      setSuggestions(results);
      setShowDropdown(results.length > 0);
    } catch {
      setSuggestions([]);
    } finally {
      setLoading(false);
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

  const handleSelect = (entity: EntityRef) => {
    setQuery("");
    setSuggestions([]);
    setShowDropdown(false);
    setHighlightedSuggestionIndex(-1);
    resetBreadcrumb();
    pushBreadcrumb(entity);
    navigate(`/${entity.type}/${entity.id}`);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!showDropdown || suggestions.length === 0) return;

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
      case "Escape":
        setShowDropdown(false);
        setHighlightedSuggestionIndex(-1);
        break;
      default:
        break;
    }
  };

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        inputRef.current &&
        !inputRef.current.contains(event.target as Node) &&
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node)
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
    if (highlightedSuggestionIndex >= 0 && dropdownRef.current) {
      const activeElement = dropdownRef.current.children[
        highlightedSuggestionIndex
      ] as HTMLElement;
      if (activeElement) {
        activeElement.scrollIntoView({ block: "nearest", behavior: "smooth"});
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
        <input
          ref={inputRef}
          id="entity-search"
          type="text"
          // Keep the input visually empty after selection because the chosen
          // entity is rendered below as a dedicated chip-like row.
          value={query}
          onChange={handleInputChange}
          onKeyDown={handleKeyDown}
          onFocus={() => {
            if (suggestions.length > 0) setShowDropdown(true);
          }}
          placeholder={t("searchbar.placeholder")}
          className={"search-input"}
          role="combobox"
          aria-expanded={showDropdown}
          aria-haspopup="listbox"
          aria-controls="search-suggestions"
          aria-activedescendant={
            highlightedSuggestionIndex >= 0 ? `suggestion-${highlightedSuggestionIndex}` : undefined
          }
          autoComplete="off"
        />
        {loading ? (
          <span
            className="search-spinner"
            aria-label={t("leftPanel.loading")}
          />
        ) : (
          <IconSearch className="search-icon" />
        )}
      </div>

      {showDropdown && suggestions.length > 0 && (
        <ul
          ref={dropdownRef}
          id="search-suggestions"
          className="suggestions-dropdown"
          role="listbox"
          aria-label={t("leftPanel.searchSuggestions")}
        >
          {suggestions.map((suggestion, index) => (
            <li
              key={`${suggestion.type}:${suggestion.id}`}
              id={`suggestion-${index}`}
              role="option"
              aria-selected={index === highlightedSuggestionIndex}
              className={`suggestion-item ${index === highlightedSuggestionIndex ? "active" : ""}`}
              onClick={() => handleSelect(suggestion)}
              onMouseEnter={() => setHighlightedSuggestionIndex(index)}
            >
              <span className={`entity-type-badge ${suggestion.type}`}>
                {renderEntityIcon(suggestion.type)}
              </span>
              <div className="suggestion-content">
                <ExpandableTruncatedText
                  className="suggestion-label"
                  text={suggestion.label}
                  lines={2}
                  expandLabel={t("leftPanel.showFullName")}
                  collapseLabel={t("leftPanel.hideFullName")}
                />
                {suggestion.extra && (
                  <ExpandableTruncatedText
                    className="suggestion-extra"
                    text={suggestion.extra}
                    lines={2}
                    expandLabel={t("leftPanel.showFullName")}
                    collapseLabel={t("leftPanel.hideFullName")}
                  />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      {showDropdown &&
        query.length >= 2 &&
        suggestions.length === 0 &&
        !loading && (
          <div className="no-results">{t("leftPanel.noResults")}</div>
        )}
    </div>
  );
};

export default SearchBar;
