// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import {
  useCallback,
  useEffect,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type MouseEvent,
} from "react";
import type { EntitySuggestion } from "../../../types/types";
import { PUBLICATION_YEAR_FILTER_DEBOUNCE_MS } from "../constants";
import {
  clampPublicationYearInput,
  parsePublicationFilterYearInput,
  parseYearInput,
} from "../rightPanelUtils";

interface UsePublicationYearFilterArgs {
  selectedEntity: EntitySuggestion | null;
  onChange?: (from: number | undefined, to: number | undefined) => void;
}

/**
 * Owns the publication year filter inputs: raw text state, parsed values,
 * debounced applied bounds, and the input UX handlers (ArrowDown / spinner click
 * shortcuts to fill the current year). Resets on `selectedEntity` change.
 *
 * The "applied" bounds (`publicationYearFrom` / `publicationYearTo`) are what
 * downstream data fetching consumes; they lag the raw inputs by a debounce
 * window so typing doesn't trigger a refetch on every keystroke.
 */
export function usePublicationYearFilter({
  selectedEntity,
  onChange,
}: UsePublicationYearFilterArgs) {
  const [pubYearFromRaw, setPubYearFromRaw] = useState("");
  const [pubYearToRaw, setPubYearToRaw] = useState("");
  const [publicationYearFrom, setPublicationYearFrom] = useState<
    number | undefined
  >(undefined);
  const [publicationYearTo, setPublicationYearTo] = useState<
    number | undefined
  >(undefined);

  const parsedYearFrom = parsePublicationFilterYearInput(pubYearFromRaw);
  const parsedYearTo = parsePublicationFilterYearInput(pubYearToRaw);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setPublicationYearFrom(parsedYearFrom);
      setPublicationYearTo(parsedYearTo);
    }, PUBLICATION_YEAR_FILTER_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [parsedYearFrom, parsedYearTo]);

  useEffect(() => {
    if (!selectedEntity) return;
    setPubYearFromRaw("");
    setPubYearToRaw("");
    setPublicationYearFrom(undefined);
    setPublicationYearTo(undefined);
  }, [selectedEntity]);

  useEffect(() => {
    onChange?.(publicationYearFrom, publicationYearTo);
  }, [publicationYearFrom, publicationYearTo, onChange]);

  const maxPublicationYear = new Date().getFullYear();

  const handlePubYearFromChange = useCallback(
    (e: ChangeEvent<HTMLInputElement>) => {
      const nextRaw = clampPublicationYearInput(
        e.target.value,
        maxPublicationYear,
      );
      const nextYearFrom = parsePublicationFilterYearInput(nextRaw);
      const currentYearTo = parsePublicationFilterYearInput(pubYearToRaw);

      if (
        nextYearFrom != null &&
        currentYearTo != null &&
        nextYearFrom > currentYearTo
      ) {
        setPubYearFromRaw(String(currentYearTo));
        return;
      }

      setPubYearFromRaw(nextRaw);
    },
    [maxPublicationYear, pubYearToRaw],
  );

  const handlePubYearToChange = useCallback(
    (e: ChangeEvent<HTMLInputElement>) => {
      const nextRaw = clampPublicationYearInput(
        e.target.value,
        maxPublicationYear,
      );
      const nextYearTo = parsePublicationFilterYearInput(nextRaw);
      const currentYearFrom = parsePublicationFilterYearInput(pubYearFromRaw);

      if (
        nextYearTo != null &&
        currentYearFrom != null &&
        nextYearTo < currentYearFrom
      ) {
        setPubYearToRaw(String(currentYearFrom));
        return;
      }

      setPubYearToRaw(nextRaw);
    },
    [maxPublicationYear, pubYearFromRaw],
  );

  const handlePubYearKeyDown = useCallback(
    (field: "from" | "to") => (e: KeyboardEvent<HTMLInputElement>) => {
      if (e.key !== "ArrowDown") return;

      const currentValue = field === "from" ? pubYearFromRaw : pubYearToRaw;
      if (parseYearInput(currentValue) !== 0) return;

      e.preventDefault();
      const nextValue = String(maxPublicationYear);
      if (field === "from") setPubYearFromRaw(nextValue);
      else setPubYearToRaw(nextValue);
    },
    [maxPublicationYear, pubYearFromRaw, pubYearToRaw],
  );

  const handlePubYearSpinnerMouseDown = useCallback(
    (field: "from" | "to") => (e: MouseEvent<HTMLInputElement>) => {
      const input = e.currentTarget;
      const currentValue = field === "from" ? pubYearFromRaw : pubYearToRaw;
      if (parseYearInput(currentValue) !== 0) return;

      const rect = input.getBoundingClientRect();
      const spinnerZoneWidth = 24;
      const clickedSpinner = e.clientX >= rect.right - spinnerZoneWidth;
      const clickedDownControl = e.clientY >= rect.top + rect.height / 2;

      if (!clickedSpinner || !clickedDownControl) return;

      e.preventDefault();
      const nextValue = String(maxPublicationYear);
      if (field === "from") setPubYearFromRaw(nextValue);
      else setPubYearToRaw(nextValue);
    },
    [maxPublicationYear, pubYearFromRaw, pubYearToRaw],
  );

  return {
    pubYearFromRaw,
    pubYearToRaw,
    parsedYearFrom,
    parsedYearTo,
    publicationYearFrom,
    publicationYearTo,
    maxPublicationYear,
    handlePubYearFromChange,
    handlePubYearToChange,
    handlePubYearKeyDown,
    handlePubYearSpinnerMouseDown,
  };
}
