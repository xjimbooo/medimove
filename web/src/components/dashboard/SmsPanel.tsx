import { MessageSquareText } from "lucide-react";
import { time } from "@/lib/format";
import type { Sms } from "@/lib/types";

export function SmsPanel({ messages }: { messages: Sms[] }) {
  return (
    <section className="card" id="sms">
      <h2>
        SMS <span className="muted small">simulated, nothing is sent</span>
      </h2>
      {messages.length === 0 ? (
        <p className="muted">No messages yet. Shortage alerts, runner tasks and delays send an SMS.</p>
      ) : (
        <ol className="sms">
          {messages.map((m) => (
            <li key={m.id}>
              <MessageSquareText size={18} />
              <div>
                <div className="sms-head">
                  <strong>{m.to_name}</strong>
                  <span className="muted small">
                    {m.to_number} · {time(m.at)}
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
