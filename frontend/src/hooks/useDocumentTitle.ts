// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { useEffect } from "react";

export const APP_TITLE = "Research AI";

/** Sets `document.title` to `Research AI` or `{name} - Research AI`. */
export function useDocumentTitle(name?: string) {
  useEffect(() => {
    document.title = name ? `${name} - ${APP_TITLE}` : APP_TITLE;
  }, [name]);
}
