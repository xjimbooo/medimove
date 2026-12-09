"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { useLive } from "./live";

/** GET a path from the API. Refetches when the path changes, and live when anyone changes data. */
export function useApi<T>(path: string | null) {
  const { version } = useLive();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg === "Failed to fetch" ? "Can't reach the API. Is it running?" : msg);
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    load();
  }, [load, version]);

  // If the API was down (starting up, restarted), keep trying until it answers.
  useEffect(() => {
    if (!error) return;
    const retry = setTimeout(load, 3000);
    return () => clearTimeout(retry);
  }, [error, load]);

  return { data, error, loading, reload: load };
}
