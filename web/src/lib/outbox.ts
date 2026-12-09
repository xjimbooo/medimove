"use client";

// Offline queue for phone scans. A scan is stamped with an id and the phone's time when it is
// made. If there is no signal (or Lift mode is on), it waits here and is sent, in order, when the
// signal is back. The API counts each id once, so sending twice is harmless.

import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { actorHeaders, type Role } from "./role";
import type { Transfer } from "./types";

export type ScanBody = {
  kind: "scan_out" | "heartbeat" | "scan_in";
  client_event_id: string;
  occurred_at: string;
  code?: string | null;
  zone?: string | null;
};

export type Queued = { transferId: number; role: Role; body: ScanBody };
export type Failed = { transferId: number; kind: ScanBody["kind"]; error: string };
type Result = { status: "sent"; transfer: Transfer } | { status: "queued" } | { status: "failed"; error: string };

const QUEUE_KEY = "medimove.outbox";
const LIFT_KEY = "medimove.liftMode";
const CHANGED = "medimove-outbox-changed";

/** A random id. crypto.randomUUID only exists on HTTPS, and phones on the LAN use plain http. */
export function newId(): string {
  const b = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

function read(): Queued[] {
  try {
    return JSON.parse(localStorage.getItem(QUEUE_KEY) ?? "[]");
  } catch {
    return [];
  }
}

function write(queue: Queued[]) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
  window.dispatchEvent(new Event(CHANGED));
}

export function liftMode(): boolean {
  return localStorage.getItem(LIFT_KEY) === "1";
}

export function setLiftMode(on: boolean) {
  localStorage.setItem(LIFT_KEY, on ? "1" : "0");
  window.dispatchEvent(new Event(CHANGED));
}

const offline = () => liftMode() || !navigator.onLine;

async function post(q: Queued): Promise<Transfer> {
  const res = await api<{ transfer: Transfer }>(`/transfers/${q.transferId}/events`, {
    method: "POST",
    body: JSON.stringify(q.body),
    headers: actorHeaders(q.role),
  });
  return res.transfer;
}

/** fetch() rejects with a TypeError when there is no connection; HTTP errors are plain Errors. */
const isNetworkError = (e: unknown) => e instanceof TypeError;

/** Send a scan now if we can; otherwise keep it for later. */
export async function sendScan(transferId: number, role: Role, scan: Omit<ScanBody, "client_event_id" | "occurred_at">): Promise<Result> {
  const q: Queued = {
    transferId,
    role,
    body: { ...scan, client_event_id: newId(), occurred_at: new Date().toISOString() },
  };
  // Keep order: if older scans are waiting, this one waits behind them.
  if (offline() || read().length > 0) {
    write([...read(), q]);
    void flush();
    return { status: "queued" };
  }
  try {
    return { status: "sent", transfer: await post(q) };
  } catch (e) {
    if (isNetworkError(e)) {
      write([...read(), q]);
      return { status: "queued" };
    }
    return { status: "failed", error: (e as Error).message };
  }
}

let flushing = false;
const failures: Failed[] = [];

/** Send waiting scans in order. Stops at the first connection error; drops scans the API refuses. */
export async function flush(): Promise<void> {
  if (flushing || offline()) return;
  flushing = true;
  try {
    let queue = read();
    while (queue.length > 0) {
      const [next, ...rest] = queue;
      try {
        await post(next);
      } catch (e) {
        if (isNetworkError(e)) break;
        failures.push({ transferId: next.transferId, kind: next.body.kind, error: (e as Error).message });
      }
      queue = rest;
      write(queue);
    }
  } finally {
    flushing = false;
  }
}

/** Queue state for screens, kept fresh; also retries sending every few seconds and when back online. */
export function useOutbox() {
  const [queue, setQueue] = useState<Queued[]>([]);
  const [lift, setLift] = useState(false);
  const [failed, setFailed] = useState<Failed[]>([]);

  const refresh = useCallback(() => {
    setQueue(read());
    setLift(liftMode());
    setFailed([...failures]);
  }, []);

  useEffect(() => {
    refresh();
    const retry = () => void flush().then(refresh);
    window.addEventListener(CHANGED, refresh);
    window.addEventListener("online", retry);
    const timer = setInterval(retry, 4000);
    return () => {
      window.removeEventListener(CHANGED, refresh);
      window.removeEventListener("online", retry);
      clearInterval(timer);
    };
  }, [refresh]);

  return {
    queue,
    lift,
    failed,
    setLift: (on: boolean) => {
      setLiftMode(on);
      if (!on) void flush().then(refresh);
    },
    clearFailed: () => {
      failures.length = 0;
      refresh();
    },
  };
}
