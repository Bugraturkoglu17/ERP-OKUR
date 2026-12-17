"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Check, History, Loader2, Pencil, ReceiptText, RotateCcw, X } from "lucide-react";
import { apiGet, apiPatch, getRequestErrorMessage } from "@/lib/api";
import { formatServerDateTime } from "@/lib/utils";
import { formatDateTime } from "@/components/work-order/completion-panel";

type Field = "purchase" | "sale";
type Line = {
  id: string; sku: string; name: string; unit: string; quantity: string; status: "planned" | "issued"; issued_at: string | null; fixed: boolean;
  purchase_price: string | null; purchase_catalog: string | null; purchase_manual: boolean; purchase_total: string | null;
  sale_price: string | null; sale_catalog: string | null; sale_manual: boolean; sale_total: string | null;
  profit: string;
};
type Change = { material_name: string; field: Field; old_price: string | null; new_price: string | null; reverted: boolean; changed_by_name: string | null; changed_at: string };
export type MaterialPriceView = View;
type View = {
  lines: Line[];
  totals: { purchase: string; sale: string; profit: string; margin_pct: number | null };
  missing: { purchase: number; sale: number };
  history: Change[];
};

const LABEL: Record<Field, string> = { purchase: "Alış", sale: "Satış" };
const unitPrice = (v: string | null) => (v === null ? "—" : Number(v).toLocaleString("tr-TR", { maximumFractionDigits: 4 }));
const money = (v: string | number | null) =>
  v === null ? "—" : Number(v).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const qty = (v: string) => Number(v).toLocaleString("tr-TR", { maximumFractionDigits: 3 });
/** "1.250,50" / "27,183" / "750.5" → sayı; en fazla 4 ondalık. */
const parsePrice = (v: string) => {
  let text = v.trim().replace(/\s/g, "");
  if (text.includes(",")) text = text.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(text)) text = text.replace(/\./g, "");
  if (!/^\d+(\.\d{1,4})?$/.test(text)) return NaN;
  return Number(text);
};

/**
 * Yönetici panelinde iş emri malzemelerinin alış/satış fiyatları, toplamlar ve kâr; işe özel fiyat girilir.
 * Muhasebe panelinde `data` ile hazır veri verilir ve kart salt okunurdur (`readOnly`).
 */
export function MaterialPriceCard({ workOrderId, refreshKey, depotLabel, data, readOnly = false }: {
  workOrderId: string; refreshKey: string; depotLabel?: string; data?: View; readOnly?: boolean;
}) {
  const [view, setView] = useState<View | null>(data ?? null);
  const [editing, setEditing] = useState<{ lineId: string; field: Field; value: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  const load = useCallback(() => {
    if (data) { setView(data); return; }
    apiGet<View>(`/work-orders/${workOrderId}/material-prices`).then(setView)
      .catch(() => setMessage({ ok: false, text: "Malzeme fiyatları yüklenemedi." }));
  }, [workOrderId, data]);
  useEffect(() => { load(); }, [load, refreshKey]);

  if (!view) {
    return message ? <p className="rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs font-medium text-red-700">{message.text}</p> : null;
  }
  if (!view.lines.length) return null;

  async function save(lineId: string, field: Field, value: number | null) {
    setBusy(true);
    setMessage(null);
    try {
      setView(await apiPatch<View>(`/work-orders/${workOrderId}/material-prices/${lineId}`, { [`${field}_price`]: value }));
      setEditing(null);
      setMessage({ ok: true, text: value === null ? "Katalog fiyatına dönüldü." : "Bu iş emrine özel fiyat kaydedildi; malzeme kartı değişmedi." });
    } catch (error) {
      setMessage({ ok: false, text: getRequestErrorMessage(error, "Fiyat kaydedilemedi.") });
    } finally {
      setBusy(false);
    }
  }

  function priceCell(line: Line, field: Field) {
    const price = line[`${field}_price`];
    const catalog = line[`${field}_catalog`];
    const manual = line[`${field}_manual`];
    if (readOnly) {
      return (
        <div className="text-right">
          <span className="tabular-nums text-foreground">{price === null ? <span className="text-amber-700">girilmemiş</span> : unitPrice(price)}</span>
          {manual && (
            <p className="mt-0.5 flex items-center justify-end gap-1 text-[10px] text-violet-700">
              <span className="rounded bg-violet-100 px-1 font-semibold">Özel fiyat</span>
              <span className="text-muted-foreground">Katalog: {unitPrice(catalog)}</span>
            </p>
          )}
        </div>
      );
    }
    if (editing && editing.lineId === line.id && editing.field === field) {
      const parsed = parsePrice(editing.value);
      return (
        <div className="flex items-center justify-end gap-1">
          <input autoFocus value={editing.value} inputMode="decimal" aria-label={`${line.name} ${LABEL[field].toLowerCase()} fiyatı`}
            onChange={(e) => setEditing({ ...editing, value: e.target.value })}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !Number.isNaN(parsed)) { e.preventDefault(); void save(line.id, field, parsed); }
              if (e.key === "Escape") setEditing(null);
            }}
            className={`w-24 rounded-md border bg-card px-2 py-1 text-right text-xs tabular-nums outline-none focus:border-primary ${editing.value && Number.isNaN(parsed) ? "border-red-400" : "border-border"}`} />
          <button type="button" disabled={busy || Number.isNaN(parsed)} onClick={() => void save(line.id, field, parsed)} aria-label="Kaydet"
            className="rounded-md p-1 text-emerald-700 hover:bg-emerald-50 disabled:opacity-40">{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}</button>
          <button type="button" onClick={() => setEditing(null)} aria-label="Vazgeç" className="rounded-md p-1 text-muted-foreground hover:bg-accent"><X className="h-3.5 w-3.5" /></button>
        </div>
      );
    }
    return (
      <div className="text-right">
        <button type="button" onClick={() => { setEditing({ lineId: line.id, field, value: price === null ? "" : unitPrice(price) }); setMessage(null); }}
          className="group inline-flex items-center gap-1 tabular-nums text-foreground hover:text-primary">
          {price === null ? <span className="text-amber-700">girilmemiş</span> : unitPrice(price)}
          <Pencil className="h-3 w-3 text-muted-foreground opacity-0 group-hover:opacity-100" />
        </button>
        {manual && (
          <p className="mt-0.5 flex items-center justify-end gap-1 text-[10px] text-violet-700">
            <span className="rounded bg-violet-100 px-1 font-semibold">Özel fiyat</span>
            <span className="text-muted-foreground">Katalog: {unitPrice(catalog)}</span>
            <button type="button" disabled={busy} onClick={() => void save(line.id, field, null)} title="Katalog fiyatına dön" aria-label="Katalog fiyatına dön"
              className="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"><RotateCcw className="h-3 w-3" /></button>
          </p>
        )}
      </div>
    );
  }

  const { totals, missing } = view;
  const profitTone = Number(totals.profit) < 0 ? "text-red-600" : "text-emerald-700";
  return (
    <section className="rounded-xl border-2 border-violet-200 bg-violet-50/30 p-3 sm:p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ReceiptText className="h-4 w-4 text-violet-700" />
          <h3 className="text-sm font-bold text-foreground">Malzeme Fiyatları</h3>
          <span className="text-xs text-muted-foreground">Yönetici ve muhasebe görür</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-muted-foreground">
            {view.lines.some((l) => l.fixed) ? "Fiyatlar iş tamamlanınca sabitlendi" : "İş tamamlanınca fiyatlar sabitlenir"}
          </span>
          {depotLabel && <span className="shrink-0 rounded-full border border-border bg-card px-2 py-0.5 text-[11px] font-semibold text-muted-foreground">{depotLabel}</span>}
        </div>
      </div>

      <div className="mt-3 overflow-x-auto rounded-xl border border-border bg-card">
        <table className="w-full min-w-[640px] text-xs">
          <thead className="bg-muted/50 text-left text-[11px] font-semibold text-muted-foreground">
            <tr>
              <th className="px-2 py-2">Malzeme</th><th className="px-2 py-2 text-right">Miktar</th>
              <th className="px-2 py-2 text-right">Alış (birim)</th><th className="px-2 py-2 text-right">Satış (birim)</th>
              <th className="px-2 py-2 text-right">Toplam alış</th><th className="px-2 py-2 text-right">Toplam satış</th>
              <th className="px-2 py-2 text-right">Kâr</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {view.lines.map((line) => (
              <tr key={line.id} className="align-top">
                <td className="px-2 py-2">
                  <p className="font-medium text-foreground"><span className="font-semibold text-[#d90070]">{line.sku}</span> – {line.name}</p>
                  {line.status === "planned"
                    ? <p className="text-[10px] text-muted-foreground">Planlanan · stoktan henüz düşülmedi</p>
                    : <p className="mt-0.5 flex items-center gap-1 text-[10px] font-medium text-emerald-600"><CheckCircle2 className="h-3 w-3" />Stoktan düşüldü · {formatDateTime(line.issued_at)}</p>}
                </td>
                <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums">{qty(line.quantity)} {line.unit}</td>
                <td className="whitespace-nowrap px-2 py-2">{priceCell(line, "purchase")}</td>
                <td className="whitespace-nowrap px-2 py-2">{priceCell(line, "sale")}</td>
                <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums">{money(line.purchase_total)}</td>
                <td className="whitespace-nowrap px-2 py-2 text-right tabular-nums">{money(line.sale_total)}</td>
                <td className={`whitespace-nowrap px-2 py-2 text-right font-semibold tabular-nums ${Number(line.profit) < 0 ? "text-red-600" : "text-emerald-700"}`}>{money(line.profit)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t-2 border-border bg-muted/30 font-bold">
            <tr>
              <td className="px-2 py-2.5" colSpan={4}>Toplam</td>
              <td className="whitespace-nowrap px-2 py-2.5 text-right tabular-nums">{money(totals.purchase)}</td>
              <td className="whitespace-nowrap px-2 py-2.5 text-right tabular-nums">{money(totals.sale)}</td>
              <td className={`whitespace-nowrap px-2 py-2.5 text-right tabular-nums ${profitTone}`}>
                {money(totals.profit)}{totals.margin_pct !== null && <span className="ml-1 text-[11px] font-semibold">(%{totals.margin_pct.toLocaleString("tr-TR")})</span>}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      <dl className="mt-2 grid grid-cols-3 gap-2 rounded-xl border border-violet-200 bg-card px-3 py-2 text-xs">
        <div><dt className="text-[11px] text-muted-foreground">Toplam alış</dt><dd className="font-bold tabular-nums text-foreground">{money(totals.purchase)}</dd></div>
        <div><dt className="text-[11px] text-muted-foreground">Toplam satış (fatura)</dt><dd className="font-bold tabular-nums text-foreground">{money(totals.sale)}</dd></div>
        <div><dt className="text-[11px] text-muted-foreground">{Number(totals.profit) < 0 ? "Zarar" : "Kâr"}</dt>
          <dd className={`font-bold tabular-nums ${profitTone}`}>{money(totals.profit)}{totals.margin_pct !== null && <span className="ml-1 text-[11px] font-semibold">(%{totals.margin_pct.toLocaleString("tr-TR")})</span>}</dd></div>
      </dl>

      {(missing.purchase > 0 || missing.sale > 0) && (
        <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2 py-2 text-xs text-amber-900">
          {[missing.purchase > 0 && `${missing.purchase} malzemenin alış fiyatı`, missing.sale > 0 && `${missing.sale} malzemenin satış fiyatı`].filter(Boolean).join(", ")} girilmemiş; toplamda 0 sayıldı.
          {!readOnly && "Malzeme kartından ya da buradan bu işe özel girebilirsiniz."}
        </p>
      )}
      {message && <p className={`mt-2 text-xs ${message.ok ? "text-emerald-700" : "text-red-600"}`}>{message.text}</p>}

      {view.history.length > 0 && (
        <div className="mt-3 border-t border-violet-100 pt-2">
          <button type="button" onClick={() => setShowHistory((v) => !v)} className="inline-flex items-center gap-1.5 text-xs font-semibold text-violet-700">
            <History className="h-3.5 w-3.5" />Fiyat değişiklik geçmişi ({view.history.length})
          </button>
          {showHistory && (
            <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
              {view.history.map((h, i) => (
                <li key={i}>
                  {formatServerDateTime(h.changed_at)} · {h.changed_by_name ?? "—"}: <b className="text-foreground">{h.material_name}</b>{" "}
                  {LABEL[h.field].toLowerCase()} fiyatı {unitPrice(h.old_price)} → {unitPrice(h.new_price)}{h.reverted && " (katalog fiyatına dönüldü)"}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
