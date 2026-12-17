"use client";

import { InfoHint } from "@/components/ui/info-hint";
import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { AlertTriangle, ChevronDown, ChevronUp, Loader2 } from "lucide-react";
import { MONTH_NAMES, MonthPicker } from "@/components/ui/month-picker";
import { apiGet } from "@/lib/api";
import { formatServerDateTime } from "@/lib/utils";
import { WorkerManager } from "./worker-list";

type Person = { key: string; kind: "user" | "worker"; person_id: string; name: string; job_count: number; total: string; warning_count: number };
type Missing = { work_order_id: string; title: string; completed_at: string; assigned_to_name: string | null; store_name: string };
type Summary = { month: string; total: string; paid_job_count: number; warning_count: number; people: Person[]; missing: Missing[] };
type Item = { id: string; work_order_id: string | null; warning: string | null; title: string; store_name: string; work_type_label: string; completed_at: string; amount: string; note: string | null };

const tl = (v: string | number) => `${Number(v).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`;
const monthLabel = (m: string) => { const [y, mo] = m.split("-").map(Number); return `${MONTH_NAMES[mo - 1]} ${y}`; };
const currentMonth = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
};

/** Aylık personel hakediş. Yönetici panelinde hesapsız personel yönetilir; muhasebe panelinde salt okunurdur. */
export function PersonnelPaymentsView({ accounting = false }: { accounting?: boolean }) {
  const workOrderHref = (id: string) => accounting ? `/muhasebe/is-emirleri/${id}` : `/manager/is-emirleri/${id}`;
  const [month, setMonth] = useState(currentMonth);
  const [data, setData] = useState<Summary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [openUser, setOpenUser] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, Item[]>>({});
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setOpenUser(null);
    setDetails({});
    apiGet<Summary>("/personnel-payments/monthly", { month })
      .then((res) => { if (active) { setData(res); setError(""); } })
      .catch(() => { if (active) setError("Hakediş verisi yüklenemedi."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [month, reload]);

  async function toggle(p: Person) {
    if (openUser === p.key) { setOpenUser(null); return; }
    setOpenUser(p.key);
    if (!details[p.key]) {
      try {
        const res = await apiGet<{ items: Item[] }>(`/personnel-payments/monthly/${p.kind}/${p.person_id}`, { month });
        setDetails((prev) => ({ ...prev, [p.key]: res.items }));
      } catch {
        setDetails((prev) => ({ ...prev, [p.key]: [] }));
      }
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-950">
            Personel Hakediş
            <InfoHint text={accounting
              ? "Tamamlanan iş emirlerinde yöneticinin personel için girdiği servis ücretleri. İş, tamamlandığı ayın hakedişine yazılır. Ücretleri yönetici girer; bu ekran yalnız görüntüleme içindir."
              : "Tamamlanan iş emirlerinde yöneticinin personel için girdiği servis ücretleri. İş, tamamlandığı ayın hakedişine yazılır. Ücret, iş emri sayfasındaki Personel Ücreti kartından girilir."} />
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!accounting && <WorkerManager onChanged={() => setReload((n) => n + 1)} />}
          <MonthPicker value={month} onChange={setMonth} />
        </div>
      </div>

      {error && <p className="text-sm text-red-600">{error}</p>}
      {loading && !data ? (
        <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Hakediş yükleniyor</div>
      ) : data && (
        <div className={`space-y-3 transition-opacity ${loading ? "opacity-60" : ""}`}>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {[
              [`${monthLabel(data.month)} toplamı`, tl(data.total)],
              ["Personel", String(data.people.length)],
              ["Ücret girilen iş", String(data.paid_job_count)],
              ["Ücreti girilmemiş iş", String(data.missing.length)],
            ].map(([label, value], i) => (
              <div key={label} className={`rounded-2xl border px-4 py-2.5 ${i === 3 && data.missing.length ? "border-amber-200 bg-amber-50" : "border-slate-200 bg-white"}`}>
                <p className="text-xs font-medium text-slate-500">{label}</p>
                <p className="text-lg font-bold tabular-nums text-slate-900">{value}</p>
              </div>
            ))}
          </div>

          {data.warning_count > 0 && (
            <p className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>Bu ayın <b>{data.warning_count} ücretinde</b> iş emri sonradan değişti (silindi, yeniden açıldı ya da taşerona verildi). Ücretler toplama dahil; kişinin satırını açıp kontrol edin.</span>
            </p>
          )}

          <section className="space-y-1.5">
            <h2 className="text-sm font-semibold text-slate-800">Personele göre ({monthLabel(data.month)})</h2>
            <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
              <table className="w-full min-w-[560px] text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-500">
                  <tr><th className="px-4 py-2.5">Personel</th><th className="px-4 py-2.5 text-right">İş sayısı</th><th className="px-4 py-2.5 text-right">Toplam hakediş</th><th className="w-10" /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.people.map((p) => (
                    <Fragment key={p.key}>
                      <tr onClick={() => toggle(p)} className="cursor-pointer hover:bg-slate-50">
                        <td className="px-4 py-2 font-semibold text-slate-900">
                          {p.name}
                          {p.kind === "worker" && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">Hesapsız</span>}
                          {p.warning_count > 0 && (
                            <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-[10px] font-semibold text-red-700">
                              <AlertTriangle className="h-3 w-3" />{p.warning_count} kontrol
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-2 text-right tabular-nums text-slate-600">{p.job_count}</td>
                        <td className="px-4 py-2 text-right font-semibold tabular-nums text-slate-900">{tl(p.total)}</td>
                        <td className="px-2 text-slate-400">{openUser === p.key ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}</td>
                      </tr>
                      {openUser === p.key && (
                        <tr>
                          <td colSpan={4} className="bg-slate-50/60 px-4 py-2">
                            {!details[p.key] ? (
                              <p className="flex items-center gap-2 text-xs text-slate-500"><Loader2 className="h-3.5 w-3.5 animate-spin" />Yükleniyor</p>
                            ) : (
                              <table className="w-full text-xs">
                                <thead className="text-left text-slate-500">
                                  <tr><th className="py-1.5 pr-3">Tamamlanma</th><th className="py-1.5 pr-3">Mağaza</th><th className="py-1.5 pr-3">İş emri</th><th className="py-1.5 pr-3">Tür</th><th className="py-1.5 pr-3">Açıklama</th><th className="py-1.5 text-right">Ücret</th></tr>
                                </thead>
                                <tbody className="divide-y divide-slate-200/70">
                                  {details[p.key].map((it) => (
                                    <tr key={it.id}>
                                      <td className="py-1.5 pr-3 tabular-nums text-slate-600">{formatServerDateTime(it.completed_at)}</td>
                                      <td className="py-1.5 pr-3 text-slate-700">{it.store_name ?? "—"}</td>
                                      <td className="py-1.5 pr-3">
                                        {it.work_order_id && !(accounting && it.warning)
                                          ? <Link href={workOrderHref(it.work_order_id)} className="text-blue-700 hover:underline">{it.title}</Link>
                                          : <span className="text-slate-500 line-through decoration-slate-300">{it.title}</span>}
                                        {it.warning && (
                                          <span className="ml-1.5 inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-red-50 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">
                                            <AlertTriangle className="h-3 w-3" />{it.warning}
                                          </span>
                                        )}
                                      </td>
                                      <td className="py-1.5 pr-3 text-slate-600">{it.work_type_label ?? "—"}</td>
                                      <td className="py-1.5 pr-3 text-slate-500">{it.note ?? "—"}</td>
                                      <td className="py-1.5 text-right font-semibold tabular-nums text-slate-900">{tl(it.amount)}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                  {!data.people.length && <tr><td colSpan={4} className="px-4 py-10 text-center text-slate-500">Bu ay için girilmiş personel ücreti yok.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          <section className="space-y-1.5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              {data.missing.length > 0 && <AlertTriangle className="h-4 w-4 text-amber-600" />}
              Ücreti girilmemiş tamamlanan işler ({data.missing.length})
              <InfoHint text={accounting
                ? "Bu ay tamamlanan ve henüz personel ücreti girilmemiş iş emirleri (taşeron işleri hariç). Ücreti yönetici girer."
                : "Bu ay tamamlanan ve henüz personel ücreti girilmemiş iş emirleri (taşeron işleri hariç). İşe tıklayıp Personel Ücreti kartından girin; ücret yoksa 0 yazın."} />
            </h2>
            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
              {data.missing.length ? (
                <ul className="divide-y divide-slate-100">
                  {data.missing.map((m) => (
                    <li key={m.work_order_id}>
                      <Link href={workOrderHref(m.work_order_id)} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm hover:bg-slate-50">
                        <span className="min-w-0">
                          <span className="font-semibold text-slate-900">{m.store_name}</span>
                          <span className="text-slate-500"> — {m.title}</span>
                        </span>
                        <span className="text-xs text-slate-500">{m.assigned_to_name ?? "Atanmamış"} · {formatServerDateTime(m.completed_at)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : <p className="px-4 py-8 text-center text-sm text-slate-500">Bu ay tamamlanan tüm işlerin ücreti girilmiş.</p>}
            </div>
          </section>
        </div>
      )}

    </div>
  );
}
