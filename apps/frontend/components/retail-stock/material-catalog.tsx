"use client";

import { InfoHint } from "@/components/ui/info-hint";
import { useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Search } from "lucide-react";
import { getRequestErrorMessage } from "@/lib/api";
import { DEFAULT_CURRENCY, priceForApi, priceForInput, priceText, sanitizePriceInput, type Currency } from "@/lib/currency";
import { formatQuantity, quantityForApi, quantityProblem, sanitizeQuantityInput } from "@/lib/quantity";
import { CurrencySelect } from "@/components/ui/currency-select";
import { cn } from "@/lib/utils";
import { foldText } from "@/components/retail-stock/material-picker";
import { Button } from "@/components/shadcn/button";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/shadcn/input-group";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/shadcn/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/shadcn/table";

export type CatalogMaterial = {
  id: string; sku: string; name: string; category: string | null; unit: string;
  brand?: string | null; spec?: string | null; min_stock: string;
  unit_price?: string | null; unit_currency?: Currency; purchase_price?: string | null; purchase_currency?: Currency;
};
/** Tabloda düzenlenen hücrenin değişikliği; yalnız gönderilen alanlar değişir. */
export type MaterialPatch = Partial<Pick<CatalogMaterial, "min_stock" | "unit_price" | "unit_currency" | "purchase_price" | "purchase_currency">>;

type SortKey = "sku" | "name" | "category" | "brand";
const PAGE_SIZE = 50;
const SORTERS: Record<SortKey, (a: CatalogMaterial, b: CatalogMaterial) => number> = {
  sku: (a, b) => a.sku.localeCompare(b.sku, "tr", { numeric: true }),
  name: (a, b) => a.name.localeCompare(b.name, "tr"),
  category: (a, b) => (a.category ?? "").localeCompare(b.category ?? "", "tr") || a.name.localeCompare(b.name, "tr"),
  brand: (a, b) => (a.brand ?? "").localeCompare(b.brand ?? "", "tr") || a.name.localeCompare(b.name, "tr"),
};

/**
 * Tabloda yerinde düzenlenen hücre: tıklayınca kutu olur, Enter ya da başka yere tıklama kaydeder, Esc vazgeçer.
 * `currency` verilirse yanında €, $, ₺ seçimi çıkar.
 */
function EditableCell({ text, empty, muted, label, initial, currency, sanitize, onSave }: {
  text: string | null; empty: string; muted?: boolean; label: string; initial: string; currency?: Currency;
  sanitize: (raw: string) => string; onSave: (value: string, currency?: Currency) => Promise<void>;
}) {
  const [draft, setDraft] = useState<{ value: string; currency?: Currency } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const boxRef = useRef<HTMLDivElement>(null);
  const close = () => { setDraft(null); setError(""); };

  async function commit() {
    if (!draft || busy) return;
    if (draft.value === initial && draft.currency === currency) { close(); return; }
    setBusy(true); setError("");
    try { await onSave(draft.value, draft.currency); close(); }
    catch (reason) { setError(getRequestErrorMessage(reason, "Kaydedilemedi.")); }
    finally { setBusy(false); }
  }

  if (!draft) {
    return <Button variant="link" size="sm" aria-label={`${label}: ${text ?? empty}`} onClick={() => setDraft({ value: initial, currency })}
      className={cn("h-auto p-0 text-xs tabular-nums hover:text-[#d90070]", muted || !text ? "text-muted-foreground" : "text-foreground")}>{text ?? empty}</Button>;
  }
  return (
    <div className="inline-flex flex-col items-end">
      <div ref={boxRef} className={cn("inline-flex h-7 overflow-hidden rounded-md border-2 bg-card", error ? "border-destructive" : "border-[#d90070]")}
        onBlur={(event) => { if (!boxRef.current?.contains(event.relatedTarget as Node | null) && document.hasFocus()) void commit(); }}
        onKeyDown={(event) => {
          if (event.key === "Enter") { event.preventDefault(); void commit(); }
          if (event.key === "Escape") { event.preventDefault(); close(); }
        }}>
        <input autoFocus onFocus={(event) => event.target.select()} value={draft.value} inputMode="decimal" autoComplete="off" readOnly={busy} aria-label={label}
          onChange={(event) => setDraft({ ...draft, value: sanitize(event.target.value) })}
          className="w-[4.5rem] bg-transparent px-2 text-right text-xs tabular-nums outline-none" />
        {draft.currency && <CurrencySelect value={draft.currency} disabled={busy} label={`${label} para birimi`} onChange={(next) => setDraft({ ...draft, currency: next })} className="text-xs" />}
        {busy && <span className="flex items-center px-1.5"><Loader2 className="size-3.5 animate-spin" /></span>}
      </div>
      {error && <p role="alert" className="mt-1 max-w-[12rem] whitespace-normal text-right text-[11px] text-destructive">{error}</p>}
    </div>
  );
}

/**
 * Malzeme kataloğu: tanımlı tüm stok kartları ve bilgileri. Depodan bağımsızdır, miktar göstermez;
 * hangi depoda ne kadar olduğu "Stok Durumu" sekmesindedir. Yönetici fiyatları ve kritik stok eşiğini doğrudan tabloda düzenler.
 */
export function MaterialCatalog({ materials, manager, onSave }: {
  materials: CatalogMaterial[]; manager: boolean; onSave: (id: string, patch: MaterialPatch) => Promise<void>;
}) {
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("sku");
  const [page, setPage] = useState(1);

  const rows = useMemo(() => {
    const terms = foldText(search).split(/\s+/).filter(Boolean);
    return materials
      .filter((item) => {
        const haystack = foldText([item.sku, item.name, item.spec, item.brand, item.category].filter(Boolean).join(" "));
        return terms.every((term) => haystack.includes(term));
      })
      .sort(SORTERS[sortKey]);
  }, [materials, search, sortKey]);

  useEffect(() => { setPage(1); }, [search, sortKey]);
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const current = Math.min(page, pageCount);
  const visible = rows.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);

  const priceCell = (item: CatalogMaterial, field: "unit" | "purchase") => {
    const value = item[`${field}_price`];
    const currency = item[`${field}_currency`] ?? DEFAULT_CURRENCY;
    return <EditableCell text={value ? priceText(value, currency) : null} empty="Fiyat gir" initial={priceForInput(value)} currency={currency}
      label={`${item.name} ${field === "unit" ? "birim fiyat" : "alış fiyatı"}`} sanitize={sanitizePriceInput}
      onSave={(next, code) => onSave(item.id, { [`${field}_price`]: priceForApi(next), [`${field}_currency`]: code })} />;
  };
  const thresholdText = (item: CatalogMaterial) => (Number(item.min_stock) > 0 ? `${formatQuantity(item.min_stock)} ${item.unit}` : null);
  const saveThreshold = async (item: CatalogMaterial, raw: string) => {
    const value = raw.trim();
    if (!value || Number(value.replace(",", ".")) === 0) return onSave(item.id, { min_stock: "0" });
    if (quantityProblem(value)) throw new Error("Tam sayı veya en fazla bir ondalık yazın (örn. 5 veya 0,5).");
    return onSave(item.id, { min_stock: quantityForApi(value) });
  };

  return <div className="p-4 sm:p-5">
    <h2 className="font-semibold">Malzeme kataloğu<InfoHint text="Tanımlı tüm stok kartları ve bilgileri. Depodaki miktarlar için &quot;Stok Durumu&quot; sekmesine bakın." /></h2>

    <div className="mt-5 grid gap-2 sm:grid-cols-[1fr_auto]">
      <InputGroup>
        <InputGroupAddon><Search /></InputGroupAddon>
        <InputGroupInput value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Kod, ad, marka, tip veya kategori ara" aria-label="Katalogda ara" />
      </InputGroup>
      <div className="flex items-center gap-2 text-xs text-muted-foreground">Sırala
        <Select value={sortKey} onValueChange={(value) => setSortKey(value as SortKey)}>
          <SelectTrigger className="w-40" aria-label="Sıralama"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectItem value="sku">Malzeme kodu</SelectItem>
              <SelectItem value="name">Malzeme adı</SelectItem>
              <SelectItem value="category">Kategori</SelectItem>
              <SelectItem value="brand">Marka</SelectItem>
            </SelectGroup>
          </SelectContent>
        </Select>
      </div>
    </div>

    <p className="mt-3 text-xs tabular-nums text-muted-foreground">{rows.length === 0 ? "Eşleşen malzeme yok" : `${(current - 1) * PAGE_SIZE + 1}–${Math.min(current * PAGE_SIZE, rows.length)} / ${rows.length} malzeme`}</p>

    {visible.length > 0 && <div className="mt-2 overflow-hidden rounded-lg border">
      <Table className="min-w-[860px]">
        <TableHeader>
          <TableRow className="bg-muted/50">
            <TableHead>Kod</TableHead><TableHead>Malzeme</TableHead><TableHead>Tip</TableHead>
            <TableHead>Marka</TableHead><TableHead>Kategori</TableHead><TableHead>Birim</TableHead>
            {manager && <TableHead className="min-w-[8.25rem] whitespace-nowrap text-right">Alış fiyatı<InfoHint text="Malzemenin alındığı fiyat; proje maliyeti ve kâr bununla hesaplanır. Fiyat, malzeme kullanıldığında sabitlenir: sonraki değişiklik tamamlanmış işleri ve kapanmış projeleri etkilemez. Yalnızca o gün fiyatı boş olanlar yeni fiyatı alır. Boş bırakırsanız fiyat kaldırılır." /></TableHead>}
            {manager && <TableHead className="min-w-[8.25rem] whitespace-nowrap text-right">Birim fiyat<InfoHint text="Firmanın satış fiyatı. Fiyatları yalnız yöneticiler görür; saha çalışanları görmez." /></TableHead>}
            <TableHead className="whitespace-nowrap text-right">Kritik stok eşiği<InfoHint text="Bir depodaki miktar bu değere eşit ya da altına düştüğünde malzeme kritik stok olarak işaretlenir. Boş veya 0 uyarıyı kapatır. Eşik ana depoya ve tüm araçlara aynı uygulanır." /></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {visible.map((item) => <TableRow key={item.id} className="align-top">
            <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">{item.sku}</TableCell>
            <TableCell className="font-medium">{item.name}</TableCell>
            <TableCell className="text-xs text-muted-foreground">{item.spec || "—"}</TableCell>
            <TableCell className="min-w-[7rem] text-xs text-muted-foreground [overflow-wrap:anywhere]">{item.brand || "—"}</TableCell>
            <TableCell className="text-xs text-muted-foreground">{item.category || "—"}</TableCell>
            <TableCell className="whitespace-nowrap text-xs text-muted-foreground">{item.unit}</TableCell>
            {manager && <TableCell className="whitespace-nowrap text-right text-xs tabular-nums">{priceCell(item, "purchase")}</TableCell>}
            {manager && <TableCell className="whitespace-nowrap text-right text-xs tabular-nums">{priceCell(item, "unit")}</TableCell>}
            <TableCell className="whitespace-nowrap text-right text-xs">
              {manager
                ? <EditableCell text={thresholdText(item)} empty="Eşik belirle" muted initial={Number(item.min_stock) > 0 ? formatQuantity(item.min_stock).replace(/\./g, "") : ""}
                    label={`${item.name} kritik stok eşiği`} sanitize={sanitizeQuantityInput} onSave={(next) => saveThreshold(item, next)} />
                : <span className="text-muted-foreground">{thresholdText(item) ?? "—"}</span>}
            </TableCell>
          </TableRow>)}
        </TableBody>
      </Table>
    </div>}

    {pageCount > 1 && <div className="mt-3 flex items-center justify-center gap-2 text-xs">
      <Button variant="outline" size="sm" onClick={() => setPage(current - 1)} disabled={current === 1}>Önceki</Button>
      <span className="tabular-nums text-muted-foreground">Sayfa {current} / {pageCount}</span>
      <Button variant="outline" size="sm" onClick={() => setPage(current + 1)} disabled={current === pageCount}>Sonraki</Button>
    </div>}
  </div>;
}
