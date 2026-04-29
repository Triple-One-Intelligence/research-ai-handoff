// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// features/entity/hooks/useEntity.ts
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { getEntity } from "../api";
import type { EntityRef } from "../types/types";

/**
 * Resolves route params into an `EntityRef` and redirects to home on invalid/missing input.
 *
 * Errors from `getEntity` are handled internally (toast via interceptor + redirect),
 * so callers only consume `{ entity, loading }`.
 */
export function useEntity(type?: string, id?: string) {
  const [entity, setEntity] = useState<EntityRef | null>(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    if (!type || !id) {
      navigate("/");
      return;
    }

    let cancelled = false;

    async function load() {
      try {
        setLoading(true);

        const data = await getEntity(type!, id!);

        if (!cancelled) {
          setEntity(data);
        }
      } catch {
        // Toast already shown by axios interceptor.
        if (!cancelled) {
          navigate("/");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    load();

    return () => {
      cancelled = true;
    };
  }, [type, id, navigate]);

  return { entity, loading };
}
