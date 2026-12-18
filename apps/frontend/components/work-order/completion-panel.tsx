"use client";

import { InfoHint } from "@/components/ui/info-hint";
import { useCallback, useMemo, useRef, useState } from "react";
import { AlertCircle, Boxes, Check, CheckCircle2, ExternalLink, FileText, Loader2, Plus, Search, Trash2, Upload, X } from "lucide-react";
import { Button } from "@/components/shadcn/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/shadcn/dialog";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/shadcn/input-group";
import { Separator } from "@/components/shadcn/separator";
import { apiDelete, apiGet, apiPut, getRequestErrorMessage } from "@/lib/api";
import { uploadFormData } from "@/lib/upload";
import { formatQuantity, parseQuantity, quantityForApi, quantityProblem, sanitizeQuantityInput } from "@/lib/quantity";
import { MaterialPicker, MaterialTitle, foldText } from "@/components/retail-stock/material-picker";

export type ServiceForm = {
  id: string; file_name?: string | null; file_size_bytes?: number | null;
  uploaded_by_name?: string | null; uploaded_at: string; url?: string | null;
};

export type CompletionMaterial = {
  id: string; material_id: string; sku: string; name: string; spec?: string | null; unit: string;
  quantity: string | number; depot_name: string; depot_plate?: string | null;
  status: "planned" | "issued"; issued_at?: string | null;
};

type StockItem = { material_id: string; sku: string; name: string; unit: string; spec?: string | null; brand?: string | null; quantity: string | number };
type Row = { key: string; materialId: string; quantity: string };

export const formatDateTime = (iso?: string | null) => {
  if (!iso) return "";
  const utc = /(Z|[+-]\d{2}:?\d{2})$/.test(iso) ? iso : `${iso}Z`;
  return new Date(utc).toLocaleString("tr-TR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
};

let rowSeed = 0;
const newRow = (materialId = "", quantity = ""): Row => ({ key: `row-${++rowSeed}`, materialId, quantity });

/**
 * Servis formu + kullanılan malzemeler durumu. Sayfa düzeyinde tutulur; çünkü
 * aşama sekmesi her çizimde yeniden kurulur ve yerel durum kaybolurdu.
 */
export function useWorkOrderCompletion(workOrderId: string | undefined, depotId: string | null | undefined) {
  const [forms, setForms] = useState<ServiceForm[]>([]);
  const [lines, setLines] = useState<CompletionMaterial[]>([]);
  const [stock, setStock] = useState<StockItem[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState<number | null>(null);
  const [error, setError] = useState("");
  const dirtyRef = useRef(false);
  const rowsRef = useRef<Row[]>([]);
  rowsRef.current = rows;

  const markDirty = (value: boolean) => { dirtyRef.current = value; setDirty(value); };

  const reload = useCallback(async () => {
    if (!workOrderId) return;
    const [formRows, lineRows, stockRows] = await Promise.all([
      apiGet<ServiceForm[]>(`/work-orders/${workOrderId}/service-forms`).catch(() => [] as ServiceForm[]),
      apiGet<CompletionMaterial[]>(`/work-orders/${workOrderId}/materials`).catch(() => [] as CompletionMaterial[]),
      depotId
        ? apiGet<StockItem[]>("/retail-stock/stock", { depot_id: depotId }).catch(() => [] as StockItem[])
        : Promise.resolve([] as StockItem[]),
    ]);
    setForms(Array.isArray(formRows) ? formRows : []);
    const safeLines = Array.isArray(lineRows) ? lineRows : [];
    setLines(safeLines);
    setStock(Array.isArray(stockRows) ? stockRows : []);
    // Kullanıcı yazarken sunucu verisi taslağın üstüne yazılmaz.
    if (!dirtyRef.current) {
      setRows(safeLines.filter((line) => line.status === "planned").map((line) => newRow(line.material_id, String(Number(line.quantity)))));
    }
  }, [workOrderId, depotId]);

  const availableOf = useCallback(
    (materialId: string) => Number(stock.find((item) => item.material_id === materialId)?.quantity ?? 0),
    [stock],
  );

  const rowProblem = useCallback((row: Row) => {
    if (!row.materialId && !row.quantity) return "";
    if (!row.materialId) return "Malzeme seçin.";
    const invalid = quantityProblem(row.quantity);
    if (invalid) return invalid;
    const quantity = parseQuantity(row.quantity);
    const available = availableOf(row.materialId);
    if (quantity > available) return `Cep depoda en fazla ${formatQuantity(available)} var.`;
    return "";
  }, [availableOf]);

  /** Verilen listeyi sunucuya yazar. Geçersiz satır varsa hata verir ve kaydetmez.
   *  Kayıttan sonra yalnız sunucu verisi (fiyat, stok) yenilenir; ekrandaki satırlar
   *  yeniden kurulmaz ki kullanıcı yazarken kutudan düşmesin. */
  const writeRows = useCallback(async (snapshot: Row[]) => {
    const filled = snapshot.filter((row) => row.materialId || row.quantity);
    const invalid = filled.find((row) => rowProblem(row));
    if (invalid) throw new Error(rowProblem(invalid));
    const seen = new Set<string>();
    for (const row of filled) {
      if (seen.has(row.materialId)) throw new Error("Aynı malzeme listede birden fazla kez var.");
      seen.add(row.materialId);
    }
    setSaving(true); setError("");
    try {
      await apiPut(`/work-orders/${workOrderId}/materials`, {
        materials: filled.map((row) => ({ material_id: row.materialId, quantity: quantityForApi(row.quantity) })),
      });
      await reload();
      if (rowsRef.current === snapshot) markDirty(false);
    } catch (reason) {
      const message = getRequestErrorMessage(reason, "Malzeme listesi kaydedilemedi.");
      setError(message);
      throw new Error(message);
    } finally { setSaving(false); }
  }, [workOrderId, reload, rowProblem]);

  // Kayıtlar sırayla gider (hızlı ekle-sil art arda gelirse eskisi yenisinin üstüne yazmasın).
  const saveChain = useRef<Promise<void>>(Promise.resolve());
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const clearTimer = () => { if (saveTimer.current) { clearTimeout(saveTimer.current); saveTimer.current = null; } };

  /** Listeyi kaydeder (tamamlamadan hemen önce de çağrılır). */
  const saveMaterials = useCallback(async (snapshot?: Row[]) => {
    clearTimer();
    const run = saveChain.current.then(() => writeRows(snapshot ?? rowsRef.current));
    saveChain.current = run.catch(() => undefined);
    return run;
  }, [writeRows]);

  /** Liste değişince kendiliğinden kaydedilir (18.12.2026): miktar yazılırken kısa bir
   *  beklemeyle, ekleme / silme / malzeme değişiminde hemen. Hatalı satır varsa beklenir. */
  const commitRows = (next: Row[], delay = 0) => {
    markDirty(true);
    rowsRef.current = next;
    setRows(next);
    clearTimer();
    if (next.some((row) => rowProblem(row))) return;
    const save = () => { void saveMaterials(next).catch(() => undefined); };
    if (delay) saveTimer.current = setTimeout(save, delay); else save();
  };
  const updateRow = (key: string, patch: Partial<Row>) =>
    commitRows(rowsRef.current.map((row) => (row.key === key ? { ...row, ...patch } : row)), patch.quantity !== undefined ? 900 : 0);
  const addMaterial = (materialId: string, quantity: string) => commitRows([...rowsRef.current, newRow(materialId, quantity)]);
  const removeRow = (key: string) => commitRows(rowsRef.current.filter((row) => row.key !== key));
  /** Miktar kutusundan çıkınca bekleyen kayıt hemen gönderilir. */
  const flushSave = () => { if (saveTimer.current) { clearTimer(); void saveMaterials().catch(() => undefined); } };

  const uploadForm = useCallback(async (file: File) => {
    setError("");
    const body = new FormData();
    body.append("file", file);
    setUploading(0);
    try {
      await uploadFormData(`/work-orders/${workOrderId}/service-forms`, { formData: body, onProgress: setUploading });
      await reload();
    } catch (reason) {
      setError(getRequestErrorMessage(reason, "Servis formu yüklenemedi."));
    } finally { setUploading(null); }
  }, [workOrderId, reload]);

  const removeForm = useCallback(async (formId: string) => {
    setError("");
    try {
      await apiDelete(`/work-orders/${workOrderId}/service-forms/${formId}`);
      await reload();
    } catch (reason) { setError(getRequestErrorMessage(reason, "Servis formu silinemedi.")); }
  }, [workOrderId, reload]);

  return {
    forms, lines, stock, rows, dirty, saving, uploading, error, setError,
    hasForm: forms.length > 0, availableOf, rowProblem, updateRow, addMaterial, removeRow, flushSave,
    saveMaterials, uploadForm, removeForm, reload,
  };
}

export type WorkOrderCompletion = ReturnType<typeof useWorkOrderCompletion>;

/** Aşama listesinde "Tamamlandı" aşamasının hemen üstünde gösterilir. */
/** hideIssuedList: tamamlanmış işte stoktan düşülen liste gizlenir (yöneticide aynı liste fiyat kartında gösterilir). */
export function CompletionPanel({ c, closed, depotLabel, hideIssuedList = false }: { c: WorkOrderCompletion; closed: boolean; depotLabel?: string; hideIssuedList?: boolean }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const issued = c.lines.filter((line) => line.status === "issued");
  const chosen = useMemo(() => new Set(c.rows.map((row) => row.materialId)), [c.rows]);
  const options = c.stock.filter((item) => Number(item.quantity) > 0);
  const [adding, setAdding] = useState(false);
  const hasProblem = c.rows.some((row) => c.rowProblem(row));

  return (
    <div className="space-y-3">
      {c.error && (
        <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs font-medium text-red-700">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{c.error}
        </div>
      )}

      {/* Servis Formu */}
      <section className="rounded-xl border-2 border-border bg-card p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
            <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
            <div>
              <h3 className="text-sm font-bold text-foreground">Servis Formu<InfoHint text="Yalnızca imzalı servis formunun fotoğrafı veya PDF&apos;i. Tamamlamak için zorunludur." /></h3>
            </div>
          </div>
          <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold ${c.hasForm ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-700"}`}>
            {c.hasForm ? "Yüklendi" : "Bekleniyor"}
          </span>
        </div>

        {c.forms.length > 0 && (
          <ul className="mt-3 divide-y divide-border rounded-xl border border-border">
            {c.forms.map((form) => (
              <li key={form.id} className="flex items-center gap-3 px-3 py-2">
                <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-foreground">{form.file_name ?? "Servis formu"}</p>
                  <p className="text-[11px] text-muted-foreground">{[form.uploaded_by_name, formatDateTime(form.uploaded_at)].filter(Boolean).join(" · ")}</p>
                </div>
                {form.url && (
                  <a href={form.url} target="_blank" rel="noreferrer" className="rounded-lg p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground" aria-label="Servis formunu aç">
                    <ExternalLink className="h-4 w-4" />
                  </a>
                )}
                {!closed && (
                  <button type="button" onClick={() => { if (confirm("Bu servis formu silinsin mi?")) void c.removeForm(form.id); }} className="rounded-lg p-1.5 text-muted-foreground hover:bg-red-50 hover:text-red-600" aria-label="Servis formunu sil">
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        {!closed && (
          <div className="mt-3">
            <input ref={fileRef} type="file" accept="image/*,application/pdf" className="hidden"
              onChange={(event) => { const file = event.target.files?.[0]; if (file) void c.uploadForm(file); event.target.value = ""; }} />
            <button type="button" disabled={c.uploading !== null} onClick={() => fileRef.current?.click()}
              className="inline-flex items-center gap-2 rounded-xl border border-border bg-card px-3.5 py-2 text-xs font-semibold text-foreground hover:bg-accent disabled:opacity-50">
              {c.uploading !== null ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              {c.uploading !== null ? `Yükleniyor %${c.uploading}` : c.hasForm ? "Başka Sayfa Ekle" : "Servis Formu Yükle"}
            </button>
          </div>
        )}
      </section>

      {/* Kullanılan Malzemeler */}
      {!(closed && hideIssuedList && issued.length > 0) && <section className="rounded-xl border-2 border-border bg-card p-3 sm:p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
            <Boxes className="h-4 w-4 shrink-0 text-muted-foreground" />
            <div>
              <h3 className="text-sm font-bold text-foreground">Kullanılan Malzemeler<InfoHint text={closed ? "Bu iş tamamlandı; aşağıdaki malzemeler cep depodan düşüldü." : "Metraj veya adet yazın. Tamamlandı denildiğinde bu miktarlar cep depodan otomatik düşer ve yöneticiye bildirilir."} /></h3>
            </div>
          </div>
          {depotLabel && <span className="shrink-0 rounded-full border border-border px-2 py-0.5 text-[11px] font-semibold text-muted-foreground">{depotLabel}</span>}
        </div>

        {closed ? (
          issued.length === 0 ? (
            <p className="mt-3 rounded-xl bg-muted/50 px-3 py-2.5 text-xs text-muted-foreground">Bu iş için malzeme kullanımı girilmedi; stoktan düşülen malzeme yok.</p>
          ) : (
            <ul className="mt-3 divide-y divide-border rounded-xl border border-border">
              {issued.map((line) => (
                <li key={line.id} className="flex items-center justify-between gap-3 px-3 py-2.5">
                  <div className="min-w-0"><p className="text-sm font-medium text-foreground"><MaterialTitle sku={line.sku} name={line.name} spec={line.spec} /></p></div>
                  <div className="shrink-0 text-right"><p className="text-sm font-semibold text-foreground">{formatQuantity(line.quantity)} {line.unit}</p><p className="flex items-center justify-end gap-1 text-[11px] font-medium text-emerald-600"><CheckCircle2 className="h-3 w-3" />Stoktan düşüldü · {formatDateTime(line.issued_at)}</p></div>
                </li>
              ))}
            </ul>
          )
        ) : (
          <>
            <div className="mt-3 space-y-2">
              {c.rows.length === 0 && <p className="rounded-xl bg-muted/50 px-3 py-2.5 text-xs text-muted-foreground">Henüz malzeme eklenmedi. Malzeme kullanılmadıysa boş bırakabilirsiniz.</p>}
              {c.rows.map((row) => {
                const problem = c.rowProblem(row);
                const item = c.stock.find((stockItem) => stockItem.material_id === row.materialId);
                return (
                  <div key={row.key} className={`rounded-lg border p-1.5 ${problem ? "border-red-300 bg-red-50" : "border-border"}`}>
                    <div className="flex items-center gap-1.5">
                      <div className="min-w-0 flex-1">
                        <MaterialPicker compact value={row.materialId} onChange={(id) => c.updateRow(row.key, { materialId: id })} disabledIds={chosen}
                          options={options.map((option) => ({ id: option.material_id, name: option.name, spec: option.spec, brand: option.brand, sku: option.sku, hint: `Stok ${formatQuantity(option.quantity)} ${option.unit}` }))} />
                      </div>
                      <div className="relative w-[4.6rem] shrink-0">
                        <input inputMode="decimal" autoComplete="off" value={row.quantity} placeholder="0" aria-label="Miktar"
                          onChange={(event) => c.updateRow(row.key, { quantity: sanitizeQuantityInput(event.target.value) })}
                          onBlur={c.flushSave}
                          className="w-full rounded-lg border border-border bg-card py-1.5 pl-1.5 pr-8 text-right text-xs outline-none focus:border-primary" />
                        <span className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 text-[10px] text-muted-foreground">{item?.unit ?? ""}</span>
                      </div>
                      <button type="button" onClick={() => c.removeRow(row.key)} className="shrink-0 rounded-md p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600" aria-label="Satırı sil"><Trash2 className="h-3.5 w-3.5" /></button>
                    </div>
                    {problem && <p className="mt-1 px-1 text-[11px] font-medium text-red-700">{problem}</p>}
                  </div>
                );
              })}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button type="button" onClick={() => setAdding(true)} disabled={options.length === 0}
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3 py-2 text-xs font-semibold text-foreground hover:bg-accent disabled:opacity-50">
                <Plus className="h-3.5 w-3.5" />Malzeme Ekle
              </button>
              {c.dirty && !c.saving && !hasProblem && c.error
                ? <button type="button" onClick={() => void c.saveMaterials().catch(() => undefined)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-3.5 py-2 text-xs font-semibold text-white hover:bg-primary/90">
                    Tekrar kaydet
                  </button>
                : c.saving || (c.dirty && !hasProblem)
                ? <span className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground"><Loader2 className="h-3 w-3 animate-spin" />Kaydediliyor…</span>
                : c.dirty
                  ? <span className="text-[11px] font-medium text-amber-700">Hatalı satır düzeltilince liste kaydedilir.</span>
                  : c.rows.length > 0 && <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700"><CheckCircle2 className="h-3 w-3" />Liste kaydedildi</span>}
              {options.length === 0 && <span className="text-[11px] text-muted-foreground">Cep depoda stok yok.</span>}
            </div>
            <MaterialAddDialog open={adding} onClose={() => setAdding(false)} stock={options} disabledIds={chosen}
              onAdd={(materialId, quantity) => { c.addMaterial(materialId, quantity); setAdding(false); }} />
          </>
        )}
      </section>}
    </div>
  );
}

/** "Malzeme Ekle": arayıp malzemeyi seçtirir, miktarı aynı pencerede sorar (18.12.2026).
 *  Boş satır açılmaz; "Ekle" ile satır listeye girer ve liste kendiliğinden kaydedilir. */
function MaterialAddDialog({ open, onClose, stock, disabledIds, onAdd }: {
  open: boolean; onClose: () => void; stock: StockItem[]; disabledIds: Set<string>;
  onAdd: (materialId: string, quantity: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<StockItem | null>(null);
  const [quantity, setQuantity] = useState("");
  const [error, setError] = useState("");

  const visible = useMemo(() => {
    const terms = foldText(query).split(/\s+/).filter(Boolean);
    if (terms.length === 0) return stock;
    return stock.filter((item) => {
      const haystack = foldText([item.name, item.spec, item.brand, item.sku].filter(Boolean).join(" "));
      return terms.every((term) => haystack.includes(term));
    });
  }, [stock, query]);

  const reset = () => { setQuery(""); setPicked(null); setQuantity(""); setError(""); };
  const close = () => { reset(); onClose(); };
  const pick = (item: StockItem) => { setPicked(item); setQuantity(""); setError(""); };
  const submit = () => {
    if (!picked) return;
    const problem = quantityProblem(quantity);
    if (problem) { setError(problem); return; }
    if (parseQuantity(quantity) > Number(picked.quantity)) {
      setError(`Cep depoda en fazla ${formatQuantity(picked.quantity)} ${picked.unit} var.`);
      return;
    }
    onAdd(picked.material_id, quantity);
    reset();
  };

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) close(); }}>
      <DialogContent onCloseAutoFocus={(event) => event.preventDefault()}
        className="flex max-h-[88dvh] flex-col gap-0 overflow-hidden p-0 sm:max-h-[80dvh] sm:max-w-lg [&>button:last-child]:hidden">
        <DialogTitle className="sr-only">Malzeme ekle</DialogTitle>
        <DialogDescription className="sr-only">Malzemeyi arayıp seçin, sonra kullanılan miktarı yazın.</DialogDescription>
        {!picked ? (
          <>
            <div className="flex items-center gap-2 p-3">
              <InputGroup className="min-w-0 flex-1">
                <InputGroupAddon><Search /></InputGroupAddon>
                <InputGroupInput autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Ad, tip, marka veya kod ara" aria-label="Malzeme ara" className="text-base sm:text-sm" />
              </InputGroup>
              <Button variant="ghost" size="icon" onClick={close} aria-label="Kapat"><X /></Button>
            </div>
            <Separator />
            <ul className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-[env(safe-area-inset-bottom)]">
              {visible.length === 0 && <li className="p-6 text-center text-sm text-muted-foreground">Eşleşen malzeme yok.</li>}
              {visible.map((item) => {
                const inList = disabledIds.has(item.material_id);
                return (
                  <li key={item.material_id} className="border-b last:border-0">
                    <button type="button" disabled={inList} onClick={() => pick(item)}
                      className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-accent disabled:cursor-not-allowed disabled:opacity-40">
                      <span className="min-w-0 flex-1">
                        <MaterialTitle sku={item.sku} name={item.name} spec={item.spec} className="block text-sm font-semibold" />
                        <span className="mt-0.5 block break-words text-xs text-muted-foreground">
                          {[item.brand, `Stok ${formatQuantity(item.quantity)} ${item.unit}`, inList && "Listede var"].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      {inList && <Check className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        ) : (
          <form className="flex flex-col pb-[env(safe-area-inset-bottom)]" onSubmit={(event) => { event.preventDefault(); submit(); }}>
            <div className="flex items-start gap-2 bg-primary/5 px-4 py-3">
              <div className="min-w-0 flex-1">
                <MaterialTitle sku={picked.sku} name={picked.name} spec={picked.spec} className="block text-sm font-semibold" />
                <p className="mt-0.5 text-xs text-muted-foreground">
                  Stok {formatQuantity(picked.quantity)} {picked.unit} ·{" "}
                  <button type="button" onClick={() => setPicked(null)} className="font-medium underline underline-offset-2 hover:text-foreground">Başka malzeme seç</button>
                </p>
              </div>
              <Button type="button" variant="ghost" size="icon" onClick={close} aria-label="Kapat"><X /></Button>
            </div>
            <Separator />
            <div className="p-4">
              <label htmlFor="material-add-quantity" className="text-xs font-semibold text-muted-foreground">Miktar</label>
              <div className="mt-1.5 flex items-center gap-2">
                <div className="relative min-w-0 flex-1">
                  <input id="material-add-quantity" autoFocus inputMode="decimal" autoComplete="off" value={quantity} placeholder="0"
                    onChange={(event) => { setQuantity(sanitizeQuantityInput(event.target.value)); setError(""); }}
                    className={`w-full rounded-xl border-2 bg-card py-2.5 pl-3 pr-16 text-lg font-semibold tabular-nums outline-none focus:border-primary ${error ? "border-red-400" : "border-border"}`} />
                  <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-sm text-muted-foreground">{picked.unit}</span>
                </div>
                <button type="submit"
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-700">
                  <CheckCircle2 className="h-4 w-4" />Ekle
                </button>
              </div>
              {error && <p className="mt-1.5 text-xs font-medium text-red-700">{error}</p>}
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
