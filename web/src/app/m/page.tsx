"use client";

import { Footprints, Monitor, Stethoscope } from "lucide-react";
import Link from "next/link";
import { MobileFrame } from "@/components/MobileFrame";

export default function PhoneHome() {
  return (
    <MobileFrame title="MediMove" subtitle="Phone screens">
      <p className="muted">Who is using this phone?</p>
      <Link href="/m/runner" className="role-card">
        <Footprints size={28} />
        <span>
          <strong>Runner</strong>
          <span>Ravi · pick up, carry and deliver stock</span>
        </span>
      </Link>
      <Link href="/m/nurse" className="role-card">
        <Stethoscope size={28} />
        <span>
          <strong>Nurse</strong>
          <span>Aina · Ward B · ask for stock, see what is coming</span>
        </span>
      </Link>
      <Link href="/dashboard" className="role-card muted-card">
        <Monitor size={28} />
        <span>
          <strong>Desktop dashboard</strong>
          <span>Supervisor and store screens</span>
        </span>
      </Link>
    </MobileFrame>
  );
}
