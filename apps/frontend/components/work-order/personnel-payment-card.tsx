"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, History, Loader2, Plus, Save, Trash2, UserPlus, Wallet, X } from "lucide-react";
import { apiGet, apiPost, apiPut, getRequestErrorMessage } from "@/lib/api";
import { formatServerDateTime } from "@/lib/utils";

type Kind = "user" | "worker";
type Entry = { key: string; kind: Kind; person_id: string; name: string; amount: string; note: string | null; updated_at?: string; updated_by_name?: string | null };
type HistoryRow = { name: string; old_amount: string | null; new_amount: string | null; changed_by_name: string | null; changed_at: string };
type View = {
  eligible: boolean; reason: string | null;
  assigned_user: { key: string; kind: Kind; id: string; name: string } | null;
  entries: Entry[]; total: string; history: HistoryRow[];
};
type Staff = { key: string; kind: Kind; id: string; name: string };
type Row = { key: string; kind: Kind; person_id: string; name: string; amount: string; note: string };
const NEW_WORKER = "__new__";

const tl = (v: string | number | null) =>
  v === null || v === "" ? "—" : `${Number(v).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`;
const parseAmount = (v: string) => {
  // Türkçe yazım: "1.500,50" veya "750,5"; virgül yoksa "1.500" binlik, "750.5" ondalık sayılır.
  let text = v.trim().replace(/\s/g, "");
  if (text.includes(",")) text = text.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(text)) text = text.replace(/\./g, "");
  if (!text || !/^\d+(\.\d+)?$/.test(text)) return NaN;
  const n = Number(text);
  return Number.isFinite(n) && n >= 0 && Math.round(n * 100) === n * 100 ? n : NaN;
};
const toInput = (v: string) => {
  const n = Number(v);
  return n.toLocaleString("tr-TR", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 });
};

/** Tamamlanan iş emrinde işe giden personelin servis ücreti (yalnız yönetici). */
export function PersonnelPaymentCard({ workOrderId, status }: { workOrderId: string; status: string }) {
  const [view, setView] = useState<View | null>(null);
  const [staff, setStaff] = useState<Staff[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [newWorker, setNewWorker] = useState<{ name: string; phone: string } | null>(null);
  const [creating, setCreating] = useState(false);

  const applyView = useCallback((data: View) => {
    setView(data);
    setRows(data.entries.length
      ? data.entries.map((e) => ({ key: e.key, kind: e.kind, person_id: e.person_id, name: e.name, amount: toInput(e.amount), note: e.note ?? "" }))
      : data.assigned_user
        ? [{ key: data.assigned_user.key, kind: "user" as const, person_id: data.assigned_user.id, name: data.assigned_user.name, amount: "", note: "" }]
        : []);
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiGet<View>(`/personnel-payments/work-orders/${workOrderId}`),
      apiGet<Staff[]>("/personnel-payments/staff"),
    ]).then(([data, people]) => { if (active) { applyView(data); setStaff(people); } })
      .catch(() => { if (active) setMessage({ ok: false, text: "Personel ücretleri yüklenemedi." }); });
    return () => { active = false; };
  }, [applyView, status, workOrderId]);

  const dirty = useMemo(() => {
    if (!view) return false;
    const saved = view.entries.map((e) => `${e.key}|${Number(e.amount)}|${e.note ?? ""}`).sort().join(";");
    const current = rows.map((r) => `${r.key}|${parseAmount(r.amount)}|${r.note.trim()}`).sort().join(";");
    return saved !== current;
  }, [rows, view]);
  const invalid = rows.some((r) => Number.isNaN(parseAmount(r.amount)));
  const total = rows.reduce((sum, r) => sum + (Number.isNaN(parseAmount(r.amount)) ? 0 : parseAmount(r.amount)), 0);
  const addable = staff.filter((s) => !rows.some((r) => r.key === s.key));
  const addableUsers = addable.filter((s) => s.kind === "user");
  const addableWorkers = addable.filter((s) => s.kind === "worker");
  const addRow = (s: Staff) => setRows((prev) => [...prev, { key: s.key, kind: s.kind, person_id: s.id, name: s.name, amount: "", note: "" }]);

  if (!view) return null;
  if (!view.eligible && !view.entries.length) {
    // Ücretsiz, tamamlanmamış işte kart gösterilmez; taşeron işinde neden gösterildiği açıklanır.
    // Ücret girilmişse kart açık kalır: ücretler kaybolmaz, yönetici düzeltebilir/kaldırabilir.
    if (!["completed", "approved"].includes(status)) return null;
    return (
      <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
        <div className="flex items-center gap-2"><Wallet className="h-4 w-4 text-muted-foreground" /><h2 className="text-sm font-bold text-foreground">Personel Ücreti</h2></div>
        <p className="mt-2 text-sm text-muted-foreground">{view.reason}</p>
      </div>
    );
  }

  async function save() {
    if (invalid || saving) return;
    setSaving(true);
    setMessage(null);
    try {
      const data = await apiPut<View>(`/personnel-payments/work-orders/${workOrderId}`, {
        entries: rows.map((r) => ({ kind: r.kind, person_id: r.person_id, amount: parseAmount(r.amount), note: r.note.trim() || null })),
      });
      applyView(data);
      setMessage({ ok: true, text: "Personel ücretleri kaydedildi; Personel Hakediş bölümüne işlendi." });
    } catch (error) {
      setMessage({ ok: false, text: getRequestErrorMessage(error, "Ücretler kaydedilemedi.") });
    } finally {
      setSaving(false);
    }
  }

  async function createWorker() {
    if (!newWorker || creating) return;
    const name = newWorker.name.trim();
    if (name.length < 2) { setMessage({ ok: false, text: "Personel adını yazın." }); return; }
    setCreating(true);
    setMessage(null);
    try {
      const w = await apiPost<{ id: string; key: string; name: string }>("/personnel-payments/workers", { full_name: name, phone: newWorker.phone.trim() || null });
      const person: Staff = { key: w.key, kind: "worker", id: w.id, name: w.name };
      setStaff((prev) => [...prev, person]);
      addRow(person);
      setNewWorker(null);
    } catch (error) {
      setMessage({ ok: false, text: getRequestErrorMessage(error, "Personel eklenemedi.") });
    } finally {
      setCreating(false);
    }
  }

  const update = (i: number, patch: Partial<Row>) => setRows((prev) => prev.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <div className="rounded-xl border border-violet-200 bg-violet-50/40 px-3 py-2.5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Wallet className="h-4 w-4 text-violet-700" />
          <h2 className="text-sm font-bold text-foreground">Personel Ücreti</h2>
          <span className="text-xs text-muted-foreground">Yönetici ve muhasebe görür</span>
        </div>
        <div className="flex items-center gap-2">
          {view.entries.length > 0 && !dirty
            ? <span className="rounded-full border border-violet-200 bg-card px-2 py-0.5 text-[11px] font-semibold text-violet-700">Kaydedildi · {tl(view.total)}</span>
            : <span className="text-xs text-muted-foreground">Toplam: <b className="tabular-nums text-foreground">{tl(total)}</b></span>}
          <button type="button" onClick={save} disabled={!dirty || invalid || saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300">
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}Kaydet
          </button>
        </div>
      </div>

      {!view.eligible && (
        <p className="mt-2 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{view.reason} Girilmiş ücretler hakedişte sayılmaya devam ediyor; gerekirse buradan düzeltebilir veya kaldırabilirsiniz. Yeni personel eklenemez.</span>
        </p>
      )}

      {rows.length > 0 && <div className="mt-2 divide-y divide-border rounded-lg border border-border bg-card">
        {rows.map((r, i) => (
          <div key={r.key} className="grid gap-1.5 px-2.5 py-1.5 sm:grid-cols-[1fr_120px_1.4fr_auto] sm:items-center">
            <p className="truncate text-sm font-semibold text-foreground">
              {r.name}
              {r.kind === "worker" && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">Hesapsız</span>}
            </p>
            <label className="relative">
              <input value={r.amount} inputMode="decimal" placeholder="0,00" aria-label={`${r.name} ücreti`}
                onChange={(e) => update(i, { amount: e.target.value })}
                className={`w-full rounded-md border bg-card py-1 pl-2 pr-6 text-right text-sm tabular-nums outline-none focus:border-violet-500 ${r.amount && Number.isNaN(parseAmount(r.amount)) ? "border-red-400" : "border-border"}`} />
              <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-xs text-muted-foreground">₺</span>
            </label>
            <input value={r.note} maxLength={500} placeholder="Açıklama (isteğe bağlı)" aria-label={`${r.name} açıklama`}
              onChange={(e) => update(i, { note: e.target.value })}
              className="w-full rounded-md border border-border bg-card px-2 py-1 text-sm outline-none focus:border-violet-500" />
            <button type="button" onClick={() => setRows((prev) => prev.filter((_, j) => j !== i))} aria-label={`${r.name} kaldır`}
              className="justify-self-end rounded-md p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600">
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>}

      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5">
        {!view.eligible ? <span /> : newWorker ? (
          <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50/60 p-1.5">
            <UserPlus className="h-4 w-4 text-amber-700" />
            <input autoFocus value={newWorker.name} maxLength={200} placeholder="Ad soyad" aria-label="Yeni personel adı"
              onChange={(e) => setNewWorker({ ...newWorker, name: e.target.value })}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void createWorker(); } if (e.key === "Escape") setNewWorker(null); }}
              className="w-44 rounded-md border border-border bg-card px-2 py-1 text-xs outline-none focus:border-violet-500" />
            <input value={newWorker.phone} maxLength={30} inputMode="tel" placeholder="Telefon (isteğe bağlı)" aria-label="Yeni personel telefonu"
              onChange={(e) => setNewWorker({ ...newWorker, phone: e.target.value })}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void createWorker(); } }}
              className="w-44 rounded-md border border-border bg-card px-2 py-1 text-xs outline-none focus:border-violet-500" />
            <button type="button" onClick={createWorker} disabled={creating}
              className="inline-flex items-center gap-1 rounded-md bg-amber-600 px-2.5 py-1 text-xs font-semibold text-white disabled:opacity-60">
              {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}Ekle
            </button>
            <button type="button" onClick={() => setNewWorker(null)} aria-label="Vazgeç" className="rounded-lg p-1.5 text-muted-foreground hover:bg-card"><X className="h-4 w-4" /></button>
          </div>
        ) : (
          <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Plus className="h-3.5 w-3.5" />
            <select value="" aria-label="Personel ekle"
              onChange={(e) => {
                if (e.target.value === NEW_WORKER) { setNewWorker({ name: "", phone: "" }); return; }
                const person = staff.find((s) => s.key === e.target.value);
                if (person) addRow(person);
              }}
              className="rounded-md border border-border bg-card px-2 py-1 text-xs text-foreground outline-none focus:border-violet-500">
              <option value="">Personel ekle…</option>
              {addableUsers.length > 0 && (
                <optgroup label="Kullanıcılar">{addableUsers.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}</optgroup>
              )}
              {addableWorkers.length > 0 && (
                <optgroup label="Hesabı olmayan personel">{addableWorkers.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}</optgroup>
              )}
              <option value={NEW_WORKER}>+ Yeni personel (hesabı olmayan)…</option>
            </select>
          </label>
        )}
        {!rows.length && <span className="text-xs text-muted-foreground">Bu işe henüz personel eklenmedi.</span>}
        {invalid && (
          <span className="text-xs text-muted-foreground">
            {rows.some((r) => !r.amount.trim()) ? "Her personel için ücret girin; ücret yoksa 0 yazın." : "Ücreti sayı olarak girin (örn. 750 veya 750,50)."}
          </span>
        )}
      </div>
      {message && <p className={`mt-1.5 text-xs ${message.ok ? "text-emerald-700" : "text-red-600"}`}>{message.text}</p>}

      {view.history.length > 0 && (
        <div className="mt-2 border-t border-violet-100 pt-2">
          <button type="button" onClick={() => setShowHistory((v) => !v)} className="inline-flex items-center gap-1.5 text-xs font-semibold text-violet-700">
            <History className="h-3.5 w-3.5" />Değişiklik geçmişi ({view.history.length})
          </button>
          {showHistory && (
            <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
              {view.history.map((h, i) => (
                <li key={i}>
                  {formatServerDateTime(h.changed_at)} · {h.changed_by_name ?? "—"}: <b className="text-foreground">{h.name}</b>{" "}
                  {h.old_amount === null ? `eklendi (${tl(h.new_amount)})` : h.new_amount === null ? `kaldırıldı (${tl(h.old_amount)})` : `${tl(h.old_amount)} → ${tl(h.new_amount)}`}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/** İş emri silme penceresinde: girilmiş personel ücretlerinin hakedişte kalacağını söyler. */
export function PersonnelFeeDeleteNotice({ workOrderId }: { workOrderId: string }) {
  const [info, setInfo] = useState<{ count: number; total: string } | null>(null);
  useEffect(() => {
    let active = true;
    // Ücretleri yalnız yönetici görür; diğer roller için istek reddedilir ve uyarı gösterilmez.
    apiGet<View>(`/personnel-payments/work-orders/${workOrderId}`)
      .then((v) => { if (active && v.entries.length) setInfo({ count: v.entries.length, total: v.total }); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [workOrderId]);
  if (!info) return null;
  return (
    <p className="flex items-start gap-2 rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-xs text-violet-900">
      <Wallet className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span>Bu iş emrinde <b>{info.count} personel ücreti</b> var ({tl(info.total)}). Ücretler silinmez, Personel Hakediş&apos;te &quot;İş emri silindi&quot; etiketiyle kalır.</span>
    </p>
  );
}
