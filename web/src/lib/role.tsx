"use client";

import { createContext, useContext, useEffect, useState } from "react";

// No login in v1: you pick who you are. Every action the API records names this role and person.
export const ROLES = {
  supervisor: { label: "Supervisor", person: "Night supervisor", initials: "NS" },
  storekeeper: { label: "Storekeeper", person: "Siti (Central Store)", initials: "SS" },
  nurse: { label: "Nurse", person: "Aina (Ward B)", initials: "AW" },
  runner: { label: "Runner", person: "Ravi", initials: "RV" },
  admin: { label: "Admin", person: "System admin", initials: "AD" },
} as const;

export type Role = keyof typeof ROLES;

const STORAGE_KEY = "medimove.role";

const RoleContext = createContext<{ role: Role; setRole: (r: Role) => void }>({
  role: "supervisor",
  setRole: () => {},
});

export function RoleProvider({ children }: { children: React.ReactNode }) {
  const [role, setRoleState] = useState<Role>("supervisor");

  // Read the saved role after mount (not during render) so server and client HTML match.
  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && saved in ROLES) setRoleState(saved as Role);
  }, []);

  const setRole = (r: Role) => {
    setRoleState(r);
    localStorage.setItem(STORAGE_KEY, r);
  };

  return <RoleContext.Provider value={{ role, setRole }}>{children}</RoleContext.Provider>;
}

/**
 * A fixed role for phone screens (/m/runner, /m/nurse). It isn't saved, so opening a phone screen
 * in the same browser doesn't change who you are on the desktop screens.
 */
export function FixedRole({ role, children }: { role: Role; children: React.ReactNode }) {
  return <RoleContext.Provider value={{ role, setRole: () => {} }}>{children}</RoleContext.Provider>;
}

export function useRole() {
  return useContext(RoleContext);
}

/** Headers that tell the API who is acting (used by write requests from Day 2). */
export function actorHeaders(role: Role): Record<string, string> {
  return { "X-Actor-Role": role, "X-Actor-Name": ROLES[role].person };
}
