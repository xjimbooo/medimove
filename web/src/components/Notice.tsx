import { CircleAlert, CircleCheck, TriangleAlert, X } from "lucide-react";

type Props = { kind: "ok" | "error" | "warn"; children: React.ReactNode; onClose?: () => void };

/** Inline result message under a form: what happened, or why it was refused. */
export function Notice({ kind, children, onClose }: Props) {
  const Icon = kind === "ok" ? CircleCheck : kind === "warn" ? TriangleAlert : CircleAlert;
  return (
    <div className={`notice ${kind}`} role={kind === "error" ? "alert" : "status"}>
      <Icon size={18} />
      <div className="notice-body">{children}</div>
      {onClose && (
        <button className="icon-btn plain" aria-label="Dismiss" onClick={onClose}>
          <X size={16} />
        </button>
      )}
    </div>
  );
}
