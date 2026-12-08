"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, API_URL } from "@/lib/api";

type Health = { status: string; version: string };

export default function Home() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Health>("/health")
      .then(setHealth)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <main>
      <h1>MediMove</h1>
      <p>Hospital inventory prototype.</p>
      <p>
        API ({API_URL}):{" "}
        {health ? (
          <span className="status ok">connected, v{health.version}</span>
        ) : error ? (
          <span className="status down">not reachable: {error}</span>
        ) : (
          <span className="status">checking…</span>
        )}
      </p>
      <p>
        <Link href="/dashboard">Supervisor dashboard →</Link>
      </p>
    </main>
  );
}
