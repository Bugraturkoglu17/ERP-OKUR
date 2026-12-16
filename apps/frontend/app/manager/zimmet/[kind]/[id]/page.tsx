"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { ArrowLeft, Check, FileText, Loader2, Pencil, Plus, Printer, RotateCcw, Save, Trash2, X } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/shadcn/dialog";
import { ZimmetDocument, ZimmetPrintRoot, trDate, type ZimmetProfile, type ZimmetRow } from "@/components/assets/zimmet-document";
import { apiDelete, apiGet, apiPatch, apiPost, apiPut, getRequestErrorMessage } from "@/lib/api";
import { UNITS, type AssetItem } from "../../item-manager";

type Assignment = ZimmetRow & { item_id: string; note: string | null; return_note: string | null };
type Card = {
  person: { key: string; kind: "user" | "worker"; id: string; name: string; is_active: boolean };
  profile: ZimmetProfile;
  assignments: Assignment[];
};
type Msg = { ok: boolean; text: string } | null;

const NEW_ITEM = "__new__";
const DEPARTMENTS = ["Montaj", "Servis", "Bakım", "Depo", "Ofis", "Diğer"];
const field = "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-blue-500";
const label = "text-xs font-medium text-slate-500";
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const emptyProfile: ZimmetProfile = { position: null, department: null, phone: null, hire_date: null, depot_name: null };

export default function ZimmetPersonPage() {
  const { kind, id } = useParams<{ kind: string; id: string }>();
  const base = `/assets/people/${kind}/${id}`;
  const [card, setCard] = useState<Card | null>(null);
  const [error, setError] = useState("");
  const [items, setItems] = useState<AssetItem[]>([]);
  const [profile, setProfile] = useState<ZimmetProfile>(emptyProfile);
  const [profileMsg, setProfileMsg] = useState<Msg>(null);
  const [savingProfile, setSavingProfile] = useState(false);

  const [add, setAdd] = useState({ item_id: "", serial_no: "", quantity: "1", assigned_on: today(), note: "" });
  const [newItem, setNewItem] = useState<{ name: string; unit: string } | null>(null);
  const [addMsg, setAddMsg] = useState<Msg>(null);
  const [adding, setAdding] = useState(false);

  const [editing, setEditing] = useState<{ id: string; serial_no: string; quantity: string; assigned_on: string; note: string } | null>(null);
  const [returning, setReturning] = useState<{ id: string; returned_on: string; return_note: string } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [rowMsg, setRowMsg] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(false);
  const [doc, setDoc] = useState<{ number: string | null; issued_on: string | null } | null>(null);
  const [printing, setPrinting] = useState(false);
  const [printMsg, setPrintMsg] = useState("");

  const applyCard = useCallback((data: Card) => {
    setCard(data);
    setProfile(data.profile);
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([apiGet<Card>(base), apiGet<AssetItem[]>("/assets/items")])
      .then(([data, list]) => { if (active) { applyCard(data); setItems(list); } })
      .catch((e) => { if (active) setError(getRequestErrorMessage(e, "Zimmet kartı yüklenemedi.")); });
    return () => { active = false; };
  }, [applyCard, base]);

  function openPreview() {
    setDoc(null);
    setPrintMsg("");
    setPreview(true);
    // İçerik son yazdırılan belgeyle aynıysa önizlemede onun numarası görünür.
    apiGet<{ number: string | null; issued_on: string | null }>(`${base}/document`).then(setDoc).catch(() => undefined);
  }

  async function printDocument() {
    setPrinting(true);
    setPrintMsg("");
    try {
      const issued = await apiPost<{ number: string; issued_on: string }>(`${base}/document`, {});
      flushSync(() => setDoc(issued));
      window.print();
    } catch (e) {
      setPrintMsg(getRequestErrorMessage(e, "Belge numarası alınamadı."));
    } finally {
      setPrinting(false);
    }
  }

  async function saveProfile() {
    setSavingProfile(true);
    setProfileMsg(null);
    try {
      applyCard(await apiPut<Card>(`${base}/profile`, profile));
      setProfileMsg({ ok: true, text: "Personel bilgileri kaydedildi." });
    } catch (e) {
      setProfileMsg({ ok: false, text: getRequestErrorMessage(e, "Kaydedilemedi.") });
    } finally {
      setSavingProfile(false);
    }
  }

  async function addAssignment() {
    const quantity = Number(add.quantity);
    if (!Number.isInteger(quantity) || quantity < 1) { setAddMsg({ ok: false, text: "Adet 1 veya daha büyük bir tam sayı olmalı." }); return; }
    if (!add.assigned_on) { setAddMsg({ ok: false, text: "Zimmet tarihini seçin." }); return; }
    setAdding(true);
    setAddMsg(null);
    try {
      let itemId = add.item_id;
      if (newItem) {
        if (newItem.name.trim().length < 2) { setAddMsg({ ok: false, text: "Yeni demirbaşın adını yazın." }); return; }
        const created = await apiPost<AssetItem>("/assets/items", { name: newItem.name.trim(), unit: newItem.unit });
        setItems(await apiGet<AssetItem[]>("/assets/items"));
        itemId = created.id;
      }
      if (!itemId) { setAddMsg({ ok: false, text: "Demirbaş seçin." }); return; }
      applyCard(await apiPost<Card>(`${base}/assignments`, {
        item_id: itemId, serial_no: add.serial_no.trim() || null, quantity, assigned_on: add.assigned_on, note: add.note.trim() || null,
      }));
      setAdd({ item_id: "", serial_no: "", quantity: "1", assigned_on: add.assigned_on, note: "" });
      setNewItem(null);
      setAddMsg({ ok: true, text: "Zimmet eklendi. Yeni belgeyi yazdırıp imzalatabilirsiniz." });
    } catch (e) {
      setAddMsg({ ok: false, text: getRequestErrorMessage(e, "Zimmet eklenemedi.") });
    } finally {
      setAdding(false);
    }
  }

  async function rowAction(action: () => Promise<Card>, ok: string) {
    if (busy) return false;
    setBusy(true);
    setRowMsg(null);
    try {
      applyCard(await action());
      setRowMsg({ ok: true, text: ok });
      return true;
    } catch (e) {
      setRowMsg({ ok: false, text: getRequestErrorMessage(e, "İşlem yapılamadı.") });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit() {
    if (!editing) return;
    const quantity = Number(editing.quantity);
    if (!Number.isInteger(quantity) || quantity < 1) { setRowMsg({ ok: false, text: "Adet 1 veya daha büyük bir tam sayı olmalı." }); return; }
    if (await rowAction(() => apiPatch<Card>(`/assets/assignments/${editing.id}`, {
      serial_no: editing.serial_no.trim() || null, quantity, assigned_on: editing.assigned_on, note: editing.note.trim() || null,
    }), "Zimmet kaydı güncellendi.")) setEditing(null);
  }

  async function saveReturn() {
    if (!returning?.returned_on) return;
    if (await rowAction(() => apiPatch<Card>(`/assets/assignments/${returning.id}`, {
      returned_on: returning.returned_on, return_note: returning.return_note.trim() || null,
    }), "İade alındı; kalem belgede iade tarihiyle görünür.")) setReturning(null);
  }

  if (error) return <p className="text-sm text-red-600">{error}</p>;
  if (!card) return <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Yükleniyor</div>;

  const activeItems = items.filter((i) => i.is_active);
  const rows = card.assignments;
  const docProps = { name: card.person.name, profile: card.profile, rows, formNo: doc?.number, issuedOn: doc?.issued_on };

  return (
    <div className="space-y-3">
      <ZimmetPrintRoot {...docProps} />

      <Link href="/manager/zimmet" className="inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-900"><ArrowLeft className="h-4 w-4" />Zimmet</Link>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="flex flex-wrap items-center gap-2 text-2xl font-bold text-slate-950">
            {card.person.name}
            {card.person.kind === "worker" && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">Hesapsız</span>}
            {!card.person.is_active && <span className="rounded-full bg-slate-200 px-2 py-0.5 text-xs font-semibold text-slate-600">Pasif</span>}
          </h1>
        </div>
        <button type="button" onClick={openPreview} disabled={!rows.length}
          className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300">
          <FileText className="h-4 w-4" />Zimmet belgesi
        </button>
      </div>

      {/* Personel bilgileri */}
      <section className="rounded-2xl border border-slate-200 bg-white px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-800">Personel bilgileri</h2>
          <div className="flex items-center gap-3">
            {profileMsg && <span className={`text-sm ${profileMsg.ok ? "text-emerald-700" : "text-red-600"}`}>{profileMsg.text}</span>}
            <button type="button" onClick={saveProfile} disabled={savingProfile}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
              {savingProfile ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Kaydet
            </button>
          </div>
        </div>
        <div className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="space-y-0.5"><span className={label}>Görevi</span>
            <input value={profile.position ?? ""} maxLength={100} placeholder="ör. Montaj" onChange={(e) => setProfile({ ...profile, position: e.target.value })} className={field} /></label>
          <label className="space-y-0.5"><span className={label}>Departmanı</span>
            <input value={profile.department ?? ""} maxLength={100} list="zimmet-departments" placeholder="ör. Servis" onChange={(e) => setProfile({ ...profile, department: e.target.value })} className={field} />
            <datalist id="zimmet-departments">{DEPARTMENTS.map((d) => <option key={d} value={d} />)}</datalist></label>
          <label className="space-y-0.5"><span className={label}>Telefonu</span>
            <input value={profile.phone ?? ""} maxLength={30} inputMode="tel" onChange={(e) => setProfile({ ...profile, phone: e.target.value })} className={field} /></label>
          <label className="space-y-0.5"><span className={label}>İşe giriş tarihi</span>
            <input type="date" value={profile.hire_date ?? ""} onChange={(e) => setProfile({ ...profile, hire_date: e.target.value || null })} className={field} /></label>
          <label className="space-y-0.5"><span className={label}>Çıkış deposu</span>
            <input value={profile.depot_name ?? ""} maxLength={100} placeholder="ör. Ana depo" onChange={(e) => setProfile({ ...profile, depot_name: e.target.value })} className={field} /></label>
        </div>
      </section>

      {/* Zimmet ekle */}
      <section className="rounded-2xl border border-blue-200 bg-blue-50/40 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-800">Zimmet ekle</h2>
        <div className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_0.6fr_1fr_1.4fr_auto] lg:items-end">
          {newItem ? (
            <div className="space-y-0.5"><span className={label}>Yeni demirbaş</span>
              <div className="flex gap-2">
                <input autoFocus value={newItem.name} maxLength={200} placeholder="Demirbaş adı" aria-label="Yeni demirbaş adı"
                  onChange={(e) => setNewItem({ ...newItem, name: e.target.value })} className={field} />
                <select value={newItem.unit} onChange={(e) => setNewItem({ ...newItem, unit: e.target.value })} aria-label="Birim" className="rounded-lg border border-slate-200 bg-white px-2 text-sm">
                  {UNITS.map((u) => <option key={u}>{u}</option>)}
                </select>
                <button type="button" onClick={() => setNewItem(null)} aria-label="Listeden seç" className="rounded-lg px-2 text-slate-500 hover:bg-white"><X className="h-4 w-4" /></button>
              </div>
            </div>
          ) : (
            <label className="space-y-0.5"><span className={label}>Demirbaş</span>
              <select value={add.item_id} aria-label="Demirbaş"
                onChange={(e) => { if (e.target.value === NEW_ITEM) { setNewItem({ name: "", unit: "Adet" }); setAdd({ ...add, item_id: "" }); } else setAdd({ ...add, item_id: e.target.value }); }}
                className={field}>
                <option value="">Seçin…</option>
                {activeItems.map((i) => <option key={i.id} value={i.id}>{i.code} · {i.name}</option>)}
                <option value={NEW_ITEM}>+ Yeni demirbaş…</option>
              </select>
            </label>
          )}
          <label className="space-y-0.5"><span className={label}>Seri no</span>
            <input value={add.serial_no} maxLength={100} placeholder="isteğe bağlı" onChange={(e) => setAdd({ ...add, serial_no: e.target.value })} className={field} /></label>
          <label className="space-y-0.5"><span className={label}>Adet</span>
            <input value={add.quantity} inputMode="numeric" onChange={(e) => setAdd({ ...add, quantity: e.target.value })} className={`${field} text-right`} /></label>
          <label className="space-y-0.5"><span className={label}>Zimmet tarihi</span>
            <input type="date" value={add.assigned_on} onChange={(e) => setAdd({ ...add, assigned_on: e.target.value })} className={field} /></label>
          <label className="space-y-0.5"><span className={label}>Not</span>
            <input value={add.note} maxLength={300} placeholder="isteğe bağlı" onChange={(e) => setAdd({ ...add, note: e.target.value })} className={field} /></label>
          <button type="button" onClick={addAssignment} disabled={adding}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
            {adding ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}Ekle
          </button>
        </div>
        {addMsg && <p className={`mt-2 text-sm ${addMsg.ok ? "text-emerald-700" : "text-red-600"}`}>{addMsg.text}</p>}
      </section>

      {/* Zimmet listesi */}
      <section className="space-y-1.5">
        <h2 className="text-sm font-semibold text-slate-800">Zimmetli demirbaşlar ({rows.length})</h2>
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
          <table className="w-full min-w-[900px] text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-500">
              <tr>
                <th className="px-4 py-2.5">#</th><th className="px-3 py-2.5">No</th><th className="px-3 py-2.5">Demirbaş</th><th className="px-3 py-2.5">Seri no</th>
                <th className="px-3 py-2.5 text-right">Adet</th><th className="whitespace-nowrap px-3 py-2.5">Zimmet tarihi</th><th className="px-3 py-2.5">Durum</th><th className="w-56" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r, i) => {
                const back = Boolean(r.returned_on);
                if (editing?.id === r.id) return (
                  <tr key={r.id} className="bg-blue-50/40">
                    <td className="px-4 py-2 text-slate-500">{i + 1}</td>
                    <td className="px-3 py-2 font-mono text-xs">{r.item_code}</td>
                    <td className="px-3 py-2">
                      <p className="font-semibold text-slate-900">{r.item_name}</p>
                      <input value={editing.note} maxLength={300} placeholder="Not" aria-label="Not" onChange={(e) => setEditing({ ...editing, note: e.target.value })} className={`${field} mt-1 py-1`} />
                    </td>
                    <td className="px-3 py-2"><input value={editing.serial_no} maxLength={100} aria-label="Seri no" onChange={(e) => setEditing({ ...editing, serial_no: e.target.value })} className={`${field} py-1`} /></td>
                    <td className="px-3 py-2"><input value={editing.quantity} inputMode="numeric" aria-label="Adet" onChange={(e) => setEditing({ ...editing, quantity: e.target.value })} className={`${field} w-16 py-1 text-right`} /></td>
                    <td className="px-3 py-2"><input type="date" value={editing.assigned_on} aria-label="Zimmet tarihi" onChange={(e) => setEditing({ ...editing, assigned_on: e.target.value })} className={`${field} py-1`} /></td>
                    <td />
                    <td className="px-4 py-2 text-right">
                      <button type="button" onClick={saveEdit} disabled={busy} aria-label="Kaydet" className="rounded-lg p-1.5 text-emerald-700 hover:bg-emerald-50"><Check className="h-4 w-4" /></button>
                      <button type="button" onClick={() => setEditing(null)} aria-label="Vazgeç" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
                    </td>
                  </tr>
                );
                return (
                  <tr key={r.id} className={back ? "bg-slate-50/70 text-slate-400" : ""}>
                    <td className="px-4 py-2">{i + 1}</td>
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">{r.item_code}</td>
                    <td className="px-3 py-2">
                      <p className={`font-semibold ${back ? "" : "text-slate-900"}`}>{r.item_name}</p>
                      {r.note && <p className="text-xs text-slate-500">{r.note}</p>}
                      {back && r.return_note && <p className="text-xs text-slate-500">İade notu: {r.return_note}</p>}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">{r.serial_no ?? "—"}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{r.quantity} {r.unit}</td>
                    <td className="whitespace-nowrap px-3 py-2 tabular-nums">{trDate(r.assigned_on)}</td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {back
                        ? <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-semibold text-slate-600">İade · {trDate(r.returned_on)}</span>
                        : <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">Zimmette</span>}
                    </td>
                    <td className="whitespace-nowrap px-4 py-2 text-right">
                      {returning?.id === r.id ? (
                        <span className="inline-flex items-center gap-1">
                          <input type="date" value={returning.returned_on} aria-label="İade tarihi" onChange={(e) => setReturning({ ...returning, returned_on: e.target.value })} className="rounded-lg border border-slate-200 px-2 py-1 text-xs" />
                          <input value={returning.return_note} maxLength={300} placeholder="İade notu" aria-label="İade notu" onChange={(e) => setReturning({ ...returning, return_note: e.target.value })} className="w-28 rounded-lg border border-slate-200 px-2 py-1 text-xs" />
                          <button type="button" onClick={saveReturn} disabled={busy} className="rounded-lg bg-amber-600 px-2 py-1 text-xs font-semibold text-white">Onayla</button>
                          <button type="button" onClick={() => setReturning(null)} aria-label="Vazgeç" className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
                        </span>
                      ) : confirmDelete === r.id ? (
                        <span className="inline-flex items-center gap-1 text-xs">
                          <span className="text-red-700">Yanlış kayıt silinsin mi?</span>
                          <button type="button" disabled={busy}
                            onClick={() => rowAction(() => apiDelete(`/assets/assignments/${r.id}`).then(() => apiGet<Card>(base)), "Zimmet kaydı silindi.").then(() => setConfirmDelete(null))}
                            className="rounded-lg bg-red-600 px-2 py-1 font-semibold text-white hover:bg-red-700">Sil</button>
                          <button type="button" onClick={() => setConfirmDelete(null)} className="rounded-lg px-2 py-1 font-semibold text-slate-600 hover:bg-slate-100">Vazgeç</button>
                        </span>
                      ) : (<>
                        {!back && (
                          <button type="button" onClick={() => { setReturning({ id: r.id, returned_on: today(), return_note: "" }); setEditing(null); setConfirmDelete(null); setRowMsg(null); }}
                            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-amber-700 hover:bg-amber-50"><RotateCcw className="h-3.5 w-3.5" />İade al</button>
                        )}
                        <button type="button" aria-label={`${r.item_name} düzenle`}
                          onClick={() => { setEditing({ id: r.id, serial_no: r.serial_no ?? "", quantity: String(r.quantity), assigned_on: r.assigned_on, note: r.note ?? "" }); setReturning(null); setConfirmDelete(null); setRowMsg(null); }}
                          className="ml-1 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><Pencil className="h-4 w-4" /></button>
                        <button type="button" aria-label={`${r.item_name} sil`} title="Yanlış girilmiş kaydı sil"
                          onClick={() => { setConfirmDelete(r.id); setEditing(null); setReturning(null); setRowMsg(null); }}
                          className="ml-1 rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
                      </>)}
                    </td>
                  </tr>
                );
              })}
              {!rows.length && <tr><td colSpan={8} className="px-4 py-10 text-center text-slate-500">Bu kişiye henüz zimmet verilmedi.</td></tr>}
            </tbody>
          </table>
        </div>
        {rowMsg && <p className={`text-sm ${rowMsg.ok ? "text-emerald-700" : "text-red-600"}`}>{rowMsg.text}</p>}
      </section>

      <Dialog open={preview} onOpenChange={setPreview}>
        <DialogContent className="flex max-h-[92vh] max-w-[900px] flex-col gap-0 overflow-hidden rounded-2xl p-0">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-6 py-4 pr-14">
            <div>
              <DialogTitle className="text-base font-bold text-slate-900">Zimmet belgesi</DialogTitle>
              <DialogDescription className="text-xs text-slate-500">Yazdırıp çalışana ıslak imzalatın. Yazıcı penceresinde &quot;PDF olarak kaydet&quot; de seçebilirsiniz.</DialogDescription>
            </div>
            <div className="flex items-center gap-3">
              {printMsg && <span className="text-sm text-red-600">{printMsg}</span>}
              <button type="button" onClick={printDocument} disabled={printing}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
                {printing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Printer className="h-4 w-4" />}Yazdır
              </button>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-auto bg-slate-100 p-6">
            <div className="mx-auto w-fit bg-white p-[12mm] shadow-md"><ZimmetDocument {...docProps} /></div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
