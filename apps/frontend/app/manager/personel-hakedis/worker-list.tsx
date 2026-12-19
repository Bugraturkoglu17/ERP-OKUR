"use client";

import { useEffect, useState } from "react";
import { Check, Loader2, Pencil, Plus, Trash2, UserPlus, Users, X } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/shadcn/dialog";
import { apiDelete, apiGet, apiPatch, apiPost, getRequestErrorMessage } from "@/lib/api";

type Worker = { id: string; name: string; phone: string | null; note: string | null; is_active: boolean; job_count: number; deletable: boolean };
type Draft = { name: string; phone: string; note: string };

const input = "rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-500";
const emptyDraft: Draft = { name: "", phone: "", note: "" };

/** Programa giriş hesabı olmayan personel (yardımcı vb.): düğme + açılır pencerede ekle, düzelt, pasife al, sil. */
/** iconOnMobile: telefonda düğmede yazı gizlenir, yalnız ikon ve sayı görünür (Zimmet sayfası). */
export function WorkerManager({ onChanged, iconOnMobile = false }: { onChanged?: () => void; iconOnMobile?: boolean }) {
  const [open, setOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [workers, setWorkers] = useState<Worker[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [editing, setEditing] = useState<{ id: string } & Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const load = () => apiGet<Worker[]>("/personnel-payments/workers")
    .then(setWorkers)
    .catch(() => setMessage({ ok: false, text: "Personel listesi yüklenemedi." }));

  useEffect(() => { void load(); }, []);

  async function run(action: () => Promise<unknown>, ok: string) {
    if (busy) return;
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
    if (draft.name.trim().length < 2) { setMessage({ ok: false, text: "Personel adını yazın." }); return; }
    const done = await run(() => apiPost("/personnel-payments/workers", {
      full_name: draft.name.trim(), phone: draft.phone.trim() || null, note: draft.note.trim() || null,
    }), "Personel eklendi. İş emrindeki Personel Ücreti kartında seçilebilir.");
    if (done) setDraft(null);
  }

  async function saveEdit() {
    if (!editing) return;
    if (editing.name.trim().length < 2) { setMessage({ ok: false, text: "Personel adını yazın." }); return; }
    const done = await run(() => apiPatch(`/personnel-payments/workers/${editing.id}`, {
      full_name: editing.name.trim(), phone: editing.phone.trim() || null, note: editing.note.trim() || null,
    }), "Personel bilgileri güncellendi.");
    if (done) setEditing(null);
  }

  const setActive = (w: Worker, active: boolean) => run(
    () => apiPatch(`/personnel-payments/workers/${w.id}`, { is_active: active }),
    active ? `${w.name} yeniden aktif.` : `${w.name} pasife alındı; geçmiş hakediş ve zimmetleri korunur.`,
  );

  const remove = (w: Worker) => run(
    () => apiDelete(`/personnel-payments/workers/${w.id}`),
    `${w.name} silindi.`,
  ).then(() => setConfirmDelete(null));

  const activeCount = workers?.filter((w) => w.is_active).length ?? 0;
  const openDialog = (value: boolean) => {
    setOpen(value);
    if (!value) { setDraft(null); setEditing(null); setConfirmDelete(null); setMessage(null); }
  };

  return (
    <>
      <button type="button" onClick={() => openDialog(true)} aria-label="Hesapsız personel" title="Hesapsız personel"
        className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm transition-colors hover:bg-slate-50">
        <Users className="h-4 w-4 text-amber-600" />
        <span className={iconOnMobile ? "hidden sm:inline" : undefined}>Hesapsız personel</span>
        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold tabular-nums text-amber-800">{workers ? activeCount : "…"}</span>
      </button>

      <Dialog open={open} onOpenChange={openDialog}>
        <DialogContent className="flex max-h-[85vh] max-w-3xl flex-col gap-0 overflow-hidden rounded-2xl p-0">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-6 pb-4 pt-5 pr-14">
            <div>
              <DialogTitle className="flex items-center gap-2 text-base font-bold text-slate-900">
                <Users className="h-4 w-4 text-amber-600" />Hesabı olmayan personel
              </DialogTitle>
              {/* Açıklama ekranda gösterilmez (18.12.2026); yalnız ekran okuyucular için kalır. */}
              <DialogDescription className="sr-only">
                Programa giriş hesabı olmayan çalışanlar (ör. yardımcılar). Bu liste Personel Hakediş ve Zimmet bölümlerinde ortaktır. Pasife alınan kişi yeni kayıtlarda listelenmez, geçmiş hakediş ve zimmetleri korunur. Hiç ücreti ve zimmeti olmayan kayıt silinebilir.
              </DialogDescription>
            </div>
            {!draft && (
              <button type="button" onClick={() => { setDraft(emptyDraft); setEditing(null); setMessage(null); }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-blue-700">
                <UserPlus className="h-4 w-4" />Personel ekle
              </button>
            )}
          </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {draft && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-blue-50/40 px-4 py-3">
            <input autoFocus value={draft.name} maxLength={200} placeholder="Ad soyad" aria-label="Personel adı"
              onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              onKeyDown={(e) => { if (e.key === "Enter") void create(); if (e.key === "Escape") setDraft(null); }}
              className={`${input} w-52`} />
            <input value={draft.phone} maxLength={30} inputMode="tel" placeholder="Telefon (isteğe bağlı)" aria-label="Personel telefonu"
              onChange={(e) => setDraft({ ...draft, phone: e.target.value })} className={`${input} w-44`} />
            <input value={draft.note} maxLength={300} placeholder="Not (isteğe bağlı)" aria-label="Personel notu"
              onChange={(e) => setDraft({ ...draft, note: e.target.value })} className={`${input} min-w-[160px] flex-1`} />
            <button type="button" onClick={create} disabled={busy}
              className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-60">
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}Ekle
            </button>
            <button type="button" onClick={() => setDraft(null)} aria-label="Vazgeç" className="rounded-lg p-1.5 text-slate-500 hover:bg-white"><X className="h-4 w-4" /></button>
          </div>
        )}

        {!workers ? (
          <p className="flex items-center justify-center gap-2 px-4 py-8 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Yükleniyor</p>
        ) : workers.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="sticky top-0 z-10 bg-slate-50 text-left text-xs font-semibold text-slate-500">
                <tr><th className="px-4 py-2.5">Ad soyad</th><th className="px-4 py-2.5">Telefon</th><th className="px-4 py-2.5">Not</th><th className="px-4 py-2.5 text-right">Ücretli iş</th><th className="px-4 py-2.5">Durum</th><th className="w-48" /></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {workers.map((w) => editing?.id === w.id ? (
                  <tr key={w.id} className="bg-blue-50/40">
                    <td className="px-4 py-2"><input autoFocus value={editing.name} maxLength={200} aria-label="Ad soyad" onChange={(e) => setEditing({ ...editing, name: e.target.value })} className={`${input} w-full`} /></td>
                    <td className="px-4 py-2"><input value={editing.phone} maxLength={30} aria-label="Telefon" onChange={(e) => setEditing({ ...editing, phone: e.target.value })} className={`${input} w-full`} /></td>
                    <td className="px-4 py-2"><input value={editing.note} maxLength={300} aria-label="Not" onChange={(e) => setEditing({ ...editing, note: e.target.value })} className={`${input} w-full`} /></td>
                    <td className="px-4 py-2 text-right tabular-nums text-slate-600">{w.job_count}</td>
                    <td />
                    <td className="px-4 py-2 text-right">
                      <button type="button" onClick={saveEdit} disabled={busy} aria-label="Kaydet" className="rounded-lg p-1.5 text-emerald-700 hover:bg-emerald-50"><Check className="h-4 w-4" /></button>
                      <button type="button" onClick={() => setEditing(null)} aria-label="Vazgeç" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
                    </td>
                  </tr>
                ) : (
                  <tr key={w.id} className={w.is_active ? "" : "bg-slate-50/70 text-slate-400"}>
                    <td className={`px-4 py-2.5 font-semibold ${w.is_active ? "text-slate-900" : ""}`}>{w.name}</td>
                    <td className="px-4 py-2.5 tabular-nums">{w.phone ?? "—"}</td>
                    <td className="px-4 py-2.5">{w.note ?? "—"}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{w.job_count}</td>
                    <td className="px-4 py-2.5">
                      <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${w.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-200 text-slate-600"}`}>{w.is_active ? "Aktif" : "Pasif"}</span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-2.5 text-right">
                      {confirmDelete === w.id ? (
                        <span className="inline-flex items-center gap-1 text-xs">
                          <span className="text-red-700">Kalıcı silinsin mi?</span>
                          <button type="button" onClick={() => remove(w)} disabled={busy} className="rounded-lg bg-red-600 px-2 py-1 font-semibold text-white hover:bg-red-700">Sil</button>
                          <button type="button" onClick={() => setConfirmDelete(null)} className="rounded-lg px-2 py-1 font-semibold text-slate-600 hover:bg-slate-100">Vazgeç</button>
                        </span>
                      ) : (<>
                      <button type="button" onClick={() => { setEditing({ id: w.id, name: w.name, phone: w.phone ?? "", note: w.note ?? "" }); setMessage(null); }}
                        aria-label={`${w.name} düzenle`} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><Pencil className="h-4 w-4" /></button>
                      <button type="button" onClick={() => setActive(w, !w.is_active)} disabled={busy}
                        className="ml-1 rounded-lg px-2 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100">
                        {w.is_active ? "Pasife al" : "Aktifleştir"}
                      </button>
                      {w.deletable && (
                        <button type="button" onClick={() => { setConfirmDelete(w.id); setMessage(null); }} aria-label={`${w.name} sil`}
                          title="Hiç ücreti ve zimmeti olmadığı için silinebilir"
                          className="ml-1 rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
                      )}
                      </>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : !draft && (
          <p className="px-4 py-10 text-center text-sm text-slate-500">
            Henüz hesabı olmayan personel eklenmedi. Buradan ya da iş emrindeki Personel Ücreti kartından eklenebilir.
          </p>
        )}
      </div>
          {message && (
            <p className={`border-t border-slate-100 px-6 py-3 text-sm ${message.ok ? "text-emerald-700" : "text-red-600"}`}>{message.text}</p>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
