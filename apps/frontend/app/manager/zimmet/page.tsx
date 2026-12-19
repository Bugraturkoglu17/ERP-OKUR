"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ChevronRight, Loader2, Search } from "lucide-react";
import { InfoHint } from "@/components/ui/info-hint";
import { trDate } from "@/components/assets/zimmet-document";
import { apiGet } from "@/lib/api";
import { WorkerManager } from "../personel-hakedis/worker-list";
import { ItemManager } from "./item-manager";

type Person = {
  key: string; kind: "user" | "worker"; id: string; name: string; is_active: boolean; position: string | null;
  active_items: number; active_qty: number; returned_items: number; last_assigned_on: string | null;
};

export default function ZimmetPage() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    apiGet<Person[]>("/assets/people")
      .then((res) => { if (active) { setPeople(res); setError(""); } })
      .catch(() => { if (active) setError("Zimmet listesi yüklenemedi."); });
    return () => { active = false; };
  }, [reload]);

  const shown = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("tr-TR");
    return (people ?? []).filter((p) => !q || `${p.name} ${p.position ?? ""}`.toLocaleLowerCase("tr-TR").includes(q));
  }, [people, query]);

  return (
    <div className="space-y-3">
      {/* Başlık, arama ve "Hesapsız personel" / "Demirbaş listesi" tek satırda (18.12.2026). */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-950">
          Zimmet
          <InfoHint text="Çalışanlara teslim edilen demirbaşlar. Kişiye tıklayıp zimmet ekleyin, iade alın ve imza için zimmet belgesini yazdırın. Zimmet depo stoğundan düşmez." />
        </h1>
        {/* Telefonda başlığın altında tek satır: arama + yalnız ikonlu iki düğme. */}
        <div className="flex w-full min-w-0 items-center justify-end gap-2 sm:w-auto sm:flex-1">
          <label className="relative min-w-0 flex-1 sm:max-w-60">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Personel ara" aria-label="Personel ara"
              className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm outline-none focus:border-blue-500" />
          </label>
          <WorkerManager iconOnMobile onChanged={() => setReload((n) => n + 1)} />
          <ItemManager iconOnMobile onChanged={() => setReload((n) => n + 1)} />
        </div>
      </div>

      <section className="space-y-2">
        {error && <p className="text-sm text-red-600">{error}</p>}
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
          {!people ? (
            <p className="flex items-center justify-center gap-2 py-12 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Yükleniyor</p>
          ) : (
            <div className="min-w-[560px] text-sm">
              <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_150px_150px_44px] items-center bg-slate-50 text-xs font-semibold text-slate-500">
                <span className="px-4 py-3">Personel</span><span className="px-4 py-3">Görevi</span>
                <span className="px-4 py-3 text-center">Zimmetteki kalem</span><span className="px-4 py-3 text-center">Son zimmet</span><span />
              </div>
              <div className="divide-y divide-slate-100">
                {shown.map((p) => (
                  <Link key={p.key} href={`/manager/zimmet/${p.kind}/${p.id}`} className="group grid grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_150px_150px_44px] items-center hover:bg-slate-50">
                    <span className="px-4 py-3 font-semibold text-slate-900">
                      {p.name}
                      {p.kind === "worker" && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">Hesapsız</span>}
                      {!p.is_active && <span className="ml-2 rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-semibold text-slate-600">Pasif</span>}
                    </span>
                    <span className="truncate px-4 py-3 text-slate-600">{p.position ?? "—"}</span>
                    <span className={`px-4 py-3 text-center tabular-nums ${p.active_items ? "font-semibold text-slate-900" : "text-slate-400"}`}>{p.active_items}</span>
                    <span className="px-4 py-3 text-center tabular-nums text-slate-600">{p.last_assigned_on ? trDate(p.last_assigned_on) : "—"}</span>
                    <ChevronRight className="mx-auto h-4 w-4 text-slate-300 group-hover:text-slate-500" />
                  </Link>
                ))}
                {!shown.length && <p className="px-4 py-10 text-center text-slate-500">Eşleşen personel yok.</p>}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
