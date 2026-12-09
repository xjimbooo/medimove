"use client";

import jsQR from "jsqr";
import { Camera, CameraOff, Keyboard, QrCode as QrIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

type Hint = { label: string; code: string };
type Props = { onCode: (code: string) => void; hints?: Hint[]; busy?: boolean };

/**
 * Read a MediMove QR label with the phone camera. The camera needs HTTPS (or localhost), so it
 * also takes a typed code, and offers demo buttons that act as if a printed label were scanned.
 */
export function Scanner({ onCode, hints = [], busy }: Props) {
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [on, setOn] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  // Latest callback without restarting the camera every time the page re-renders.
  const onCodeRef = useRef(onCode);
  onCodeRef.current = onCode;

  useEffect(() => {
    if (!on) return;
    let stream: MediaStream | null = null;
    let frame = 0;
    let stopped = false;

    const tick = () => {
      if (stopped) return;
      const v = video.current;
      const c = canvas.current;
      if (v && c && v.readyState >= 2) {
        c.width = v.videoWidth;
        c.height = v.videoHeight;
        const ctx = c.getContext("2d", { willReadFrequently: true });
        if (ctx) {
          ctx.drawImage(v, 0, 0);
          const img = ctx.getImageData(0, 0, c.width, c.height);
          const hit = jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" });
          if (hit?.data) {
            if (navigator.vibrate) navigator.vibrate(80);
            setOn(false);
            onCodeRef.current(hit.data);
            return;
          }
        }
      }
      frame = requestAnimationFrame(tick);
    };

    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setProblem("The camera needs a secure (https) page. Type the code or use a demo label below.");
        setOn(false);
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
        if (stopped) return;
        if (video.current) {
          video.current.srcObject = stream;
          await video.current.play();
        }
        frame = requestAnimationFrame(tick);
      } catch {
        setProblem("Couldn't open the camera. Type the code or use a demo label below.");
        setOn(false);
      }
    })();

    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [on]);

  return (
    <div className="scanner">
      {on ? (
        <div className="viewfinder">
          <video ref={video} playsInline muted />
          <span className="aim" aria-hidden />
          <canvas ref={canvas} hidden />
          <button className="big" onClick={() => setOn(false)}>
            <CameraOff size={18} /> Stop camera
          </button>
        </div>
      ) : (
        <button className="big primary" disabled={busy} onClick={() => { setProblem(null); setOn(true); }}>
          <Camera size={20} /> Scan with camera
        </button>
      )}
      {problem && <p className="scan-problem">{problem}</p>}

      <div className="typed">
        <Keyboard size={16} />
        <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Or type the code, e.g. MM:L:WARD-B" />
        <button disabled={busy || !typed.trim()} onClick={() => { onCode(typed.trim()); setTyped(""); }}>
          Use
        </button>
      </div>

      {hints.length > 0 && (
        <div className="hints">
          <span className="muted small">Demo: tap a label as if you scanned it</span>
          {/* One button per code: the same label twice would be confusing (and breaks React's keys). */}
          {hints.filter((h, i) => hints.findIndex((x) => x.code === h.code) === i).map((h) => (
            <button key={h.code} className="hint" disabled={busy} onClick={() => onCode(h.code)}>
              <QrIcon size={16} /> {h.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
