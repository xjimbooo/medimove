"use client";

import { useCallback, useEffect, useState } from "react";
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

  useEffect(() => {
    let socket: WebSocket | null = null;
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const open = () => {
      socket = new WebSocket(wsUrl("/ws"));
      socket.onopen = () => {
        attempt = 0;
        setConnection("live");
      };
      socket.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type === "snapshot") setSnap(msg.data as Snapshot);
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
  }, []);

  /** POST one or more actions in order; stops at the first failure and shows its reason. */
  const run = useCallback(async (...steps: { path: string; body?: unknown }[]) => {
    setBusy(true);
    setError(null);
    try {
      for (const step of steps) {
        const next = await api<Snapshot>(step.path, {
          method: "POST",
          body: step.body === undefined ? undefined : JSON.stringify(step.body),
        });
        setSnap(next);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);

  return { snap, connection, error, busy, run };
}
