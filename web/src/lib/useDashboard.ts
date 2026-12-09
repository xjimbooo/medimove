"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, wsUrl } from "./api";
import type { Snapshot } from "./types";

export type Connection = "connecting" | "live" | "reconnecting";

/**
 * Live dashboard state. The WebSocket sends a full snapshot on connect and after every change
 * (from any screen), so there is no separate fetch. Reconnects with backoff up to 10 s.
 */
export function useDashboard() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [connection, setConnection] = useState<Connection>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const latestRev = useRef(0);

  // Snapshots arrive both from the WebSocket and from POST responses; keep only the newest.
  const accept = useCallback((next: Snapshot) => {
    if (next.rev < latestRev.current) return;
    latestRev.current = next.rev;
    setSnap(next);
  }, []);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const open = () => {
      socket = new WebSocket(wsUrl("/ws"));
      socket.onopen = () => {
        attempt = 0;
        // A restarted API starts a fresh clock for rev; accept its first snapshot whatever the number.
        latestRev.current = 0;
        setConnection("live");
      };
      socket.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type === "snapshot") accept(msg.data as Snapshot);
      };
      socket.onclose = () => {
        if (stopped) return;
        setConnection("reconnecting");
        timer = setTimeout(open, Math.min(1000 * 2 ** attempt++, 10_000));
      };
    };

    open();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [accept]);

  // Errors show as a toast; clear them after a while so an old one doesn't linger.
  useEffect(() => {
    if (!error) return;
    const t = setTimeout(() => setError(null), 8000);
    return () => clearTimeout(t);
  }, [error]);

  /** POST one or more actions in order; stops at the first failure and shows its reason. */
  const run = useCallback(
    async (...steps: { path: string; body?: unknown }[]) => {
      setBusy(true);
      setError(null);
      try {
        for (const step of steps) {
          const next = await api<Snapshot>(step.path, {
            method: "POST",
            body: step.body === undefined ? undefined : JSON.stringify(step.body),
          });
          accept(next);
        }
      } catch (e) {
        const msg = (e as Error).message;
        setError(msg === "Failed to fetch" ? "Can't reach the API. Is it running?" : msg);
      } finally {
        setBusy(false);
      }
    },
    [accept],
  );

  return { snap, connection, error, clearError: () => setError(null), busy, run };
}
