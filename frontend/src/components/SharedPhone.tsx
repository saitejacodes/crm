import { useState } from "react";
import { api } from "../api";

type Other = { id: number; code: string; name: string };

/** Families share a phone. When a number is already used, say so; it never blocks saving. */
export function useSharedPhone(excludeId?: number) {
  const [others, setOthers] = useState<Other[]>([]);
  async function check(phone: string) {
    const p = phone.replace(/\D/g, "").slice(-10);
    if (p.length !== 10) { setOthers([]); return; }
    try {
      setOthers(await api<Other[]>(`/api/members/phone-check?phone=${p}${excludeId ? `&exclude_id=${excludeId}` : ""}`));
    } catch { setOthers([]); }
  }
  const note = others.length ? (
    <p className="mt-1 text-sm text-[#6b5100]">
      Also used by {others.map((o) => `${o.name} (${o.code})`).join(", ")}. Fine for family.
    </p>
  ) : null;
  return { check, note };
}
