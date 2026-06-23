// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from "react";
import { fetchPersonInfo } from "../api";
import type { EntityRef, PersonInfo } from "../types/types";

/**
 * Loads small profile info (department, faculty, ORCID …) for a selected person.
 *
 * Returns `null` for organisations or while the request is pending. Errors are
 * silently dropped — the card is decorative and the global toast interceptor
 * has already shown the user a notification.
 */
export function usePersonInfo(entity: EntityRef | null): PersonInfo | null {
  // Stored alongside the source id so a stale response from a previous selection
  // can't leak into the UI for a newly-selected entity.
  const [fetched, setFetched] = useState<{ id: string; info: PersonInfo } | null>(null);

  useEffect(() => {
    if (!entity || entity.type !== "person") return;
    let cancelled = false;
    fetchPersonInfo(entity)
      .then((data) => {
        if (!cancelled) setFetched({ id: entity.id, info: data });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [entity?.id, entity?.type]);

  if (entity && entity.type === "person" && fetched?.id === entity.id) {
    return fetched.info;
  }
  return null;
}
