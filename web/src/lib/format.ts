import type { StockStatus } from "./types";

/** "8 Dec 2026" */
export function date(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** "8 Dec, 11:00 PM" */
export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });
}

/** "Tuesday, 8 December 2026" */
export function longDate(d: Date): string {
  return d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function rm(n: number): string {
  return `RM ${n.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function expiryText(days: number): string {
  if (days < 0) return `expired ${-days} d ago`;
  if (days === 0) return "expires today";
  return `in ${days} d`;
}

export const COUNT_LABEL = { open: "Counting", submitted: "Needs approval", approved: "Approved", rejected: "Recount" } as const;

export const STATUS_LABEL: Record<StockStatus, string> = {
  out: "Out of stock",
  expired: "Expired",
  low: "Low stock",
  expiring: "Expiring",
  overstock: "Overstock",
  good: "Good",
};
