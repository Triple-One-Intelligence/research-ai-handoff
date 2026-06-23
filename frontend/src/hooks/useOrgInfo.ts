// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from "react";
import { fetchOrgInfo, type OrgInfo } from "../api";
import type { EntityRef } from "../types/types";

/**
 * Loads minimal organisation info (name, UU flag) for a selected organisation.
 * Returns `null` for persons or while the request is pending; errors are
 * silently dropped (the notice is decorative).
 */
export function useOrgInfo(entity: EntityRef | null): OrgInfo | null {
  const [fetched, setFetched] = useState<{ id: string; info: OrgInfo } | null>(null);

  useEffect(() => {
    if (!entity || entity.type !== "organization") return;
    let cancelled = false;
    fetchOrgInfo(entity)
      .then((data) => {
        if (!cancelled) setFetched({ id: entity.id, info: data });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [entity?.id, entity?.type]);

  if (entity && entity.type === "organization" && fetched?.id === entity.id) {
    return fetched.info;
  }
  return null;
}
