import { useEffect } from "react";

const SITE = "CloudForge";

/** Sets the browser tab title, most specific part first. */
export function usePageTitle(...parts: Array<string | null | undefined>) {
  const title = [...parts.filter(Boolean), SITE].join(" · ");
  useEffect(() => {
    document.title = title;
  }, [title]);
}
