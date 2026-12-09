"use client";

import { Printer } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { QrCode } from "@/components/QrCode";
import { date } from "@/lib/format";
import { batchCode, locationCode } from "@/lib/qr";
import type { Location, Receipt } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function LabelsPage() {
  return (
    <Suspense>
      <Labels />
    </Suspense>
  );
}

function Labels() {
  const params = useSearchParams();
  const receiptId = params.get("receipt");
  const [copies, setCopies] = useState(1);
  const receipt = useApi<Receipt>(receiptId ? `/receipts/${receiptId}` : null);
  const locations = useApi<Location[]>(receiptId ? null : "/locations");

  return (
    <>
      <section className="panel no-print">
        <div className="panel-head">
          <div>
            <h2>{receiptId ? `QR labels for ${receipt.data?.number ?? "delivery"}` : "Shelf labels"}</h2>
            <p className="muted">
              {receiptId
                ? "One label per lot. Stick them on the boxes; scanning one tells MediMove the item, lot and expiry."
                : "One label per location. Stick them on the shelves; scanning one tells the phone where it is."}
            </p>
          </div>
          <div className="panel-tools">
            {receiptId && (
              <label className="select">
                Copies each
                <select value={copies} onChange={(e) => setCopies(Number(e.target.value))}>
                  {[1, 2, 4, 6, 10].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button className="primary" onClick={() => window.print()}>
              <Printer size={16} /> Print
            </button>
          </div>
        </div>
        {receipt.error && <div className="page-error">{receipt.error}</div>}
      </section>

      <div className="label-sheet">
        {receipt.data?.lines.flatMap((l) =>
          Array.from({ length: copies }, (_, n) => (
            <div className="label" key={`${l.batch_id}-${n}`}>
              <QrCode value={batchCode(l.batch_id)} />
              <div className="label-text">
                <strong>{l.item_name}</strong>
                <span>{l.sku}</span>
                <span>Lot {l.lot_number}</span>
                <span className="label-exp">EXP {date(l.expires_on)}</span>
              </div>
            </div>
          )),
        )}
        {locations.data?.map((loc) => (
          <div className="label" key={loc.id}>
            <QrCode value={locationCode(loc.code)} />
            <div className="label-text">
              <strong>{loc.name}</strong>
              <span>{loc.code}</span>
              <span className="kind">{loc.kind}</span>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
