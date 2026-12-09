"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { wsUrl } from "./api";

type Live = { version: number; connected: boolean };

const LiveContext = createContext<Live>({ version: 0, connected: false });

/**
 * One WebSocket to the API for the whole app. Each "changed" message bumps `version`; useApi
 * refetches when it changes, so every screen shows other people's changes within a moment.
 */
export function LiveProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<Live>({ version: 0, connected: false });

  useEffect(() => {
    let socket: WebSocket | null = null;
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let pending: ReturnType<typeof setTimeout> | undefined;

    const bump = () => {
      // Several changes in a burst (e.g. a multi-lot issue) cause one refresh.
      clearTimeout(pending);
      pending = setTimeout(() => setState((s) => ({ ...s, version: s.version + 1 })), 150);
    };

    const open = () => {
      socket = new WebSocket(wsUrl("/ws"));
      socket.onopen = () => {
        const reconnect = attempt > 0;
        attempt = 0;
        setState((s) => ({ ...s, connected: true }));
        if (reconnect) bump(); // catch up on anything missed while disconnected
      };
      socket.onmessage = (e) => {
        if (JSON.parse(e.data).type === "changed") bump();
      };
      socket.onclose = () => {
        if (stopped) return;
        setState((s) => ({ ...s, connected: false }));
        attempt += 1;
        timer = setTimeout(open, Math.min(1000 * 2 ** attempt, 10_000));
      };
    };

    open();
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearTimeout(pending);
      socket?.close();
    };
  }, []);

  return <LiveContext.Provider value={state}>{children}</LiveContext.Provider>;
}

export function useLive() {
  return useContext(LiveContext);
}
