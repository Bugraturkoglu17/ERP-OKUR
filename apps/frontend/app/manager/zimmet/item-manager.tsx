"use client";

import { useEffect, useState } from "react";
import { Check, Loader2, Package, Pencil, Plus, Trash2, X } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/shadcn/dialog";
import { apiDelete, apiGet, apiPatch, apiPost, getRequestErrorMessage } from "@/lib/api";

export type AssetItem = { id: string; code: string; name: string; unit: string; is_active: boolean; in_use: number; deletable: boolean };
type Draft = { name: string; unit: string };

const input = "rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-500";
export const UNITS = ["Adet", "Takım", "Çift", "Paket", "Metre", "Kg"];

/** Demirbaş listesi (D-0001…): düğme + açılır pencerede ekle, düzelt, pasife al, kullanılmamışsa sil. */
export function ItemManager({ onChanged, iconOnMobile = false }: { onChanged?: () => void; iconOnMobile?: boolean }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AssetItem[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [editing, setEditing] = useState<({ id: string; code: string } & Draft) | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const load = () => apiGet<AssetItem[]>("/assets/items").then(setItems)
    .catch(() => setMessage({ ok: false, text: "Demirbaş listesi yüklenemedi." }));
  useEffect(() => { void load(); }, []);

  async function run(action: () => Promise<unknown>, ok: string) {
    if (busy) return false;
    setBusy(true);
    setMessage(null);
    try {
      await action();
      await load();
      onChanged?.();
      setMessage({ ok: true, text: ok });
      return true;
    } catch (error) {
      setMessage({ ok: false, text: getRequestErrorMessage(error, "İşlem yapılamadı.") });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function create() {
    if (!draft) return;
    if (draft.name.trim().length < 2) { setMessage({ ok: false, text: "Demirbaş adını yazın." }); return; }
    if (await run(() => apiPost("/assets/items", { name: draft.name.trim(), unit: draft.unit }), "Demirbaş eklendi.")) setDraft(null);
  }

  async function saveEdit() {
    if (!editing) return;
    if (editing.name.trim().length < 2 || !editing.code.trim()) { setMessage({ ok: false, text: "Numara ve ad boş olamaz." }); return; }
    if (await run(() => apiPatch(`/assets/items/${editing.id}`, { code: editing.code.trim(), name: editing.name.trim(), unit: editing.unit }),
      "Demirbaş güncellendi.")) setEditing(null);
  }

  const activeCount = items?.filter((i) => i.is_active).length ?? 0;
  const openDialog = (value: boolean) => {
    setOpen(value);
    if (!value) { setDraft(null); setEditing(null); setConfirmDelete(null); setMessage(null); }
  };

  return (
    <>
      <button type="button" onClick={() => openDialog(true)}
        aria-label="Demirbaş listesi" title="Demirbaş listesi"
        className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm transition-colors hover:bg-slate-50">
        <Package className="h-4 w-4 text-blue-600" />
        <span className={iconOnMobile ? "hidden sm:inline" : undefined}>Demirbaş listesi</span>
        <span className="rounded-full bg-blue-50 px-2 py-0.5 text-xs font-semibold tabular-nums text-blue-700">{items ? activeCount : "…"}</span>
      </button>

      <Dialog open={open} onOpenChange={openDialog}>
        <DialogContent className="flex max-h-[85vh] max-w-3xl flex-col gap-0 overflow-hidden rounded-2xl p-0">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-6 pb-4 pr-14 pt-5">
            <div>
              <DialogTitle className="flex items-center gap-2 text-base font-bold text-slate-900">
                <Package className="h-4 w-4 text-blue-600" />Demirbaş listesi
              </DialogTitle>
              {/* Açıklama ekranda gösterilmez (18.12.2026); yalnız ekran okuyucular için kalır. */}
              <DialogDescription className="sr-only">
                Çalışanlara zimmetlenen malzemeler (mont, alet vb.). Numara otomatik verilir (D-0001); depo stoğundan ayrıdır.
                Pasife alınan demirbaş yeni zimmette seçilmez. Hiç zimmetlenmemiş kayıt silinebilir.
              </DialogDescription>
            </div>
            {!draft && (
              <button type="button" onClick={() => { setDraft({ name: "", unit: "Adet" }); setEditing(null); setMessage(null); }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-blue-700">
                <Plus className="h-4 w-4" />Demirbaş ekle
              </button>
            )}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto">
            {draft && (
              <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-blue-50/40 px-6 py-3">
                <input autoFocus value={draft.name} maxLength={200} placeholder="Demirbaş adı (ör. Softshell mont siyah S)" aria-label="Demirbaş adı"
                  onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  onKeyDown={(e) => { if (e.key === "Enter") void create(); if (e.key === "Escape") setDraft(null); }}
                  className={`${input} min-w-[240px] flex-1`} />
                <select value={draft.unit} onChange={(e) => setDraft({ ...draft, unit: e.target.value })} aria-label="Birim" className={input}>
                  {UNITS.map((u) => <option key={u}>{u}</option>)}
                </select>
                <button type="button" onClick={create} disabled={busy}
                  className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-60">
                  {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}Ekle
                </button>
                <button type="button" onClick={() => setDraft(null)} aria-label="Vazgeç" className="rounded-lg p-1.5 text-slate-500 hover:bg-white"><X className="h-4 w-4" /></button>
              </div>
            )}

            {!items ? (
              <p className="flex items-center justify-center gap-2 px-4 py-8 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Yükleniyor</p>
            ) : items.length ? (
              <table className="w-full min-w-[640px] text-sm">
                <thead className="sticky top-0 z-10 bg-slate-50 text-left text-xs font-semibold text-slate-500">
                  <tr><th className="px-6 py-2.5">No</th><th className="px-3 py-2.5">Demirbaş adı</th><th className="px-3 py-2.5">Birim</th><th className="px-3 py-2.5 text-right">Zimmette</th><th className="px-3 py-2.5">Durum</th><th className="w-44" /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((it) => editing?.id === it.id ? (
                    <tr key={it.id} className="bg-blue-50/40">
                      <td className="px-6 py-2"><input value={editing.code} maxLength={20} aria-label="Numara" onChange={(e) => setEditing({ ...editing, code: e.target.value })} className={`${input} w-24`} /></td>
                      <td className="px-3 py-2"><input autoFocus value={editing.name} maxLength={200} aria-label="Ad" onChange={(e) => setEditing({ ...editing, name: e.target.value })} className={`${input} w-full`} /></td>
                      <td className="px-3 py-2">
                        <select value={editing.unit} onChange={(e) => setEditing({ ...editing, unit: e.target.value })} aria-label="Birim" className={input}>
                          {(UNITS.includes(editing.unit) ? UNITS : [editing.unit, ...UNITS]).map((u) => <option key={u}>{u}</option>)}
                        </select>
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums text-slate-600">{it.in_use}</td>
                      <td />
                      <td className="px-4 py-2 text-right">
                        <button type="button" onClick={saveEdit} disabled={busy} aria-label="Kaydet" className="rounded-lg p-1.5 text-emerald-700 hover:bg-emerald-50"><Check className="h-4 w-4" /></button>
                        <button type="button" onClick={() => setEditing(null)} aria-label="Vazgeç" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
                      </td>
                    </tr>
                  ) : (
                    <tr key={it.id} className={it.is_active ? "" : "bg-slate-50/70 text-slate-400"}>
                      <td className="px-6 py-2.5 font-mono text-xs">{it.code}</td>
                      <td className={`px-3 py-2.5 font-semibold ${it.is_active ? "text-slate-900" : ""}`}>{it.name}</td>
                      <td className="px-3 py-2.5">{it.unit}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{it.in_use}</td>
                      <td className="px-3 py-2.5">
                        <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${it.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-200 text-slate-600"}`}>{it.is_active ? "Aktif" : "Pasif"}</span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-right">
                        {confirmDelete === it.id ? (
                          <span className="inline-flex items-center gap-1 text-xs">
                            <span className="text-red-700">Kalıcı silinsin mi?</span>
                            <button type="button" disabled={busy} onClick={() => run(() => apiDelete(`/assets/items/${it.id}`), `${it.code} silindi.`).then(() => setConfirmDelete(null))}
                              className="rounded-lg bg-red-600 px-2 py-1 font-semibold text-white hover:bg-red-700">Sil</button>
                            <button type="button" onClick={() => setConfirmDelete(null)} className="rounded-lg px-2 py-1 font-semibold text-slate-600 hover:bg-slate-100">Vazgeç</button>
                          </span>
                        ) : (<>
                          <button type="button" onClick={() => { setEditing({ id: it.id, code: it.code, name: it.name, unit: it.unit }); setDraft(null); setMessage(null); }}
                            aria-label={`${it.code} düzenle`} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><Pencil className="h-4 w-4" /></button>
                          <button type="button" disabled={busy}
                            onClick={() => run(() => apiPatch(`/assets/items/${it.id}`, { is_active: !it.is_active }), it.is_active ? `${it.code} pasife alındı.` : `${it.code} yeniden aktif.`)}
                            className="ml-1 rounded-lg px-2 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100">{it.is_active ? "Pasife al" : "Aktifleştir"}</button>
                          {it.deletable && (
                            <button type="button" onClick={() => { setConfirmDelete(it.id); setMessage(null); }} aria-label={`${it.code} sil`}
                              title="Hiç zimmetlenmediği için silinebilir"
                              className="ml-1 rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
                          )}
                        </>)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : !draft && (
              <p className="px-6 py-10 text-center text-sm text-slate-500">Henüz demirbaş eklenmedi. &quot;Demirbaş ekle&quot; ile başlayın.</p>
            )}
          </div>
          {message && <p className={`border-t border-slate-100 px-6 py-3 text-sm ${message.ok ? "text-emerald-700" : "text-red-600"}`}>{message.text}</p>}
        </DialogContent>
      </Dialog>
    </>
  );
}
