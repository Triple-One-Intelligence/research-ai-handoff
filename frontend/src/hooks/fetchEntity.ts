// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import axios from "axios";
import { getEntity } from "../api";
import { showErrorToast } from "../toast";
import type { EntityRef } from "../types/types";

/**
 * Resolves route params into an `EntityRef`.
 *
 * Returns `notFound: true` when the API responds with 404 so the caller can
 * render the NotFound page in-place (URL stays intact).
 * Other errors show a toast and redirect home, matching prior behaviour.
 */
export function useEntity(type?: string, id?: string) {
  const [entity, setEntity] = useState<EntityRef | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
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
        setNotFound(false);

        const data = await getEntity(type!, id!, { skipErrorToast: true });

        if (!cancelled) {
          setEntity(data);
        }
      } catch (error) {
        if (!cancelled) {
          if (axios.isAxiosError(error) && error.response?.status === 404) {
            setNotFound(true);
          } else {
            showErrorToast(error);
            navigate("/");
          }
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

  return { entity, loading, notFound };
}
