"use client";

import { MessageSquareText } from "lucide-react";
import { dateTime } from "@/lib/format";
import type { Sms } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function MessagesPage() {
  const sms = useApi<Sms[]>("/notifications?limit=100");
  return (
    <section className="panel">
      <h2>SMS <span className="muted small">simulated: shown here, nothing is sent</span></h2>
      <p className="muted">Suggestions go to the supervisor, approved tasks to the runner, and late runs to both.</p>
      {sms.data?.length === 0 ? (
        <p className="muted">No messages yet.</p>
      ) : (
        <ol className="sms">
          {sms.data?.map((m) => (
            <li key={m.id}>
              <MessageSquareText size={18} />
              <div>
                <div className="sms-head">
                  <strong>
                    {m.to_name} <span className="muted small">({m.to_role})</span>
                  </strong>
                  <span className="muted small">
                    {m.to_number} · {dateTime(m.sent_at)}
                  </span>
                </div>
                <div className="sms-body">{m.body}</div>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
