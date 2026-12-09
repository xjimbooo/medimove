import { STATUS_LABEL } from "@/lib/format";
import type { StockStatus } from "@/lib/types";

export function StatusPill({ status }: { status: StockStatus }) {
  return <span className={`pill status-${status}`}>{STATUS_LABEL[status]}</span>;
}
