export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** ws:// or wss:// URL on the same host as the API. */
export function wsUrl(path: string): string {
  return API_URL.replace(/^http/, "ws") + path;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    // FastAPI puts the reason in {"detail": "..."}; show that rather than just the status.
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `${res.status} ${res.statusText}`;
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}
