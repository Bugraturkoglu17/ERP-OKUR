"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, ChevronDown, ChevronRight, Loader2, Pencil, Plus, Trash2, X } from "lucide-react";
import { apiDelete, apiGet, apiPatch, apiPost, getRequestErrorMessage } from "@/lib/api";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/shadcn/dialog";

type Item = { id: string; name: string; is_active: boolean; store_count: number };
type Chain = Item & { subgroups: Item[] };
type Kind = "chain" | "subgroup";

const PATHS: Record<Kind, (id: string) => string> = {
  chain: (id) => `/projects/chains/${id}`,
  subgroup: (id) => `/projects/subgroups/${id}`,
};
const LABEL: Record<Kind, string> = { chain: "zincir", subgroup: "alt grup" };

/** Yönetici: mağaza zincirleri ve alt grupları. Bölgeler tüm zincirler için ortaktır, burada düzenlenmez.
 *  Mağazası olan kayıt silinmez. */
export function ChainManagerDialog({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const [chains, setChains] = useState<Chain[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ kind: Kind; id: string; name: string } | null>(null);
  const [adding, setAdding] = useState<{ kind: Kind; chainId: string | null; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setChains(await apiGet<Chain[]>("/projects/chains/overview"));
    } catch (e) {
      setError(getRequestErrorMessage(e, "Zincirler yüklenemedi."));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      await load();
      onChanged();
      return true;
    } catch (e) {
      setError(getRequestErrorMessage(e, "İşlem yapılamadı."));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const saveName = async () => {
    if (!editing || !editing.name.trim()) return;
    if (await run(() => apiPatch(PATHS[editing.kind](editing.id), { name: editing.name.trim() }))) setEditing(null);
  };
  const saveNew = async () => {
    if (!adding || !adding.name.trim()) return;
    const name = adding.name.trim();
    const url = adding.kind === "chain" ? "/projects/chains" : `/projects/chains/${adding.chainId}/subgroups`;
    if (await run(() => apiPost(url, { name }))) setAdding(null);
  };
  const remove = (kind: Kind, item: Item) => {
    if (!window.confirm(`"${item.name}" ${LABEL[kind]} kalıcı olarak silinsin mi?`)) return;
    void run(() => apiDelete(PATHS[kind](item.id)));
  };

  const nameInput = (value: string, onChange: (v: string) => void, onSave: () => void, onCancel: () => void, placeholder: string) => (
    <div className="flex flex-1 items-center gap-1">
      <input autoFocus value={value} maxLength={100} placeholder={placeholder} onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); onSave(); } if (e.key === "Escape") onCancel(); }}
        className="min-w-0 flex-1 rounded-md border border-border bg-card px-2 py-1 text-sm outline-none focus:border-primary" />
      <button type="button" onClick={onSave} disabled={busy || !value.trim()} aria-label="Kaydet"
        className="rounded-md p-1 text-emerald-700 hover:bg-emerald-50 disabled:opacity-40">{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}</button>
      <button type="button" onClick={onCancel} aria-label="Vazgeç" className="rounded-md p-1 text-muted-foreground hover:bg-accent"><X className="h-3.5 w-3.5" /></button>
    </div>
  );

  const row = (kind: Kind, item: Item, extra?: React.ReactNode) => {
    const isEditing = editing?.kind === kind && editing.id === item.id;
    return (
      <div className="flex items-center gap-2 py-1">
        {extra}
        {isEditing ? nameInput(editing.name, (name) => setEditing({ ...editing, name }), () => void saveName(), () => setEditing(null), "Ad") : (
          <>
            <span className={`min-w-0 flex-1 truncate text-sm ${kind === "chain" ? "font-semibold" : ""}`}>
              {item.name}
            </span>
            <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">{item.store_count.toLocaleString("tr-TR")} mağaza</span>
            <button type="button" title="Adını değiştir" aria-label={`${item.name} adını değiştir`} onClick={() => { setEditing({ kind, id: item.id, name: item.name }); setAdding(null); }}
              className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground"><Pencil className="h-3.5 w-3.5" /></button>
            {item.store_count === 0 && (kind !== "chain" || (item as Chain).subgroups.length === 0) && (
              <button type="button" title="Sil" aria-label={`${item.name} sil`} disabled={busy} onClick={() => remove(kind, item)}
                className="rounded-md p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600"><Trash2 className="h-3.5 w-3.5" /></button>
            )}
          </>
        )}
      </div>
    );
  };

  const section = (chain: Chain, kind: "subgroup", title: string, items: Item[]) => {
    const isAdding = adding?.kind === kind && adding.chainId === chain.id;
    return (
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{title} ({items.length})</p>
          {!isAdding && (
            <button type="button" onClick={() => { setAdding({ kind, chainId: chain.id, name: "" }); setEditing(null); }}
              className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"><Plus className="h-3 w-3" />Ekle</button>
          )}
        </div>
        {isAdding && <div className="py-1">{nameInput(adding.name, (name) => setAdding({ ...adding, name }), () => void saveNew(), () => setAdding(null), "Alt grup adı")}</div>}
        <div className="divide-y divide-border">
          {items.map((item) => <div key={item.id}>{row(kind, item)}</div>)}
          {!items.length && !isAdding && <p className="py-1 text-xs text-muted-foreground">Henüz yok.</p>}
        </div>
      </div>
    );
  };

  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Zincir & Alt Gruplar</DialogTitle>
          <DialogDescription>
            Mağaza zincirlerini ve alt gruplarını düzenleyin. Mağazası olan kayıt silinemez.
          </DialogDescription>
        </DialogHeader>

        {error && <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

        <div className="flex justify-end">
          {adding?.kind === "chain" ? (
            <div className="flex w-full max-w-sm">{nameInput(adding.name, (name) => setAdding({ ...adding, name }), () => void saveNew(), () => setAdding(null), "Yeni zincir adı")}</div>
          ) : (
            <button type="button" onClick={() => { setAdding({ kind: "chain", chainId: null, name: "" }); setEditing(null); }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-white hover:bg-primary/90"><Plus className="h-3.5 w-3.5" />Yeni zincir</button>
          )}
        </div>

        {chains === null ? (
          <div className="flex items-center gap-2 py-6 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" />Yükleniyor…</div>
        ) : (
          <div className="space-y-2">
            {chains.map((chain) => {
              const expanded = open === chain.id;
              return (
                <div key={chain.id} className="rounded-xl border border-border bg-card px-3 py-1.5">
                  {row("chain", chain, (
                    <button type="button" onClick={() => setOpen(expanded ? null : chain.id)} aria-label={expanded ? "Kapat" : "Aç"} className="rounded p-0.5 text-muted-foreground hover:bg-accent">
                      {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    </button>
                  ))}
                  {expanded && (
                    <div className="mt-1 border-t border-border pb-1.5 pt-2">
                      {section(chain, "subgroup", "Alt gruplar", chain.subgroups)}
                    </div>
                  )}
                </div>
              );
            })}
            {!chains.length && <p className="text-sm text-muted-foreground">Henüz mağaza zinciri yok.</p>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
