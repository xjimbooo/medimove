// What our QR labels contain. Short, so the codes stay small and scan easily.
//   MM:B:<batch id>     a box/lot of an item (printed when it is received)
//   MM:L:<location code> a shelf or location (stuck on the shelf)

export type Scanned = { kind: "batch"; batchId: number } | { kind: "location"; code: string } | { kind: "unknown"; raw: string };

export const batchCode = (batchId: number) => `MM:B:${batchId}`;
export const locationCode = (code: string) => `MM:L:${code}`;

export function parseCode(raw: string): Scanned {
  const text = raw.trim();
  const batch = /^MM:B:(\d+)$/.exec(text);
  if (batch) return { kind: "batch", batchId: Number(batch[1]) };
  const loc = /^MM:L:([A-Z0-9-]+)$/.exec(text);
  if (loc) return { kind: "location", code: loc[1] };
  return { kind: "unknown", raw: text };
}
