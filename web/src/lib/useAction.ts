"use client";

import { useCallback, useState } from "react";
import { api } from "./api";
import { actorHeaders, useRole } from "./role";

/** POST as the current role. Returns the response, or null on failure (the reason is in `error`). */
export function useAction() {
  const { role } = useRole();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const post = useCallback(
    async <T>(path: string, body: unknown): Promise<T | null> => {
      setBusy(true);
      setError(null);
      try {
        return await api<T>(path, { method: "POST", body: JSON.stringify(body), headers: actorHeaders(role) });
      } catch (e) {
        const msg = (e as Error).message;
        setError(msg === "Failed to fetch" ? "Can't reach the API. Is it running?" : msg);
        return null;
      } finally {
        setBusy(false);
      }
    },
    [role],
  );

  return { post, busy, error, clearError: () => setError(null) };
}
