"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { getRequestErrorMessage } from "@/lib/api";
import {
  CURRENCY_NAME, CURRENCY_SYMBOL, RATE_FIELD, priceForApi, priceForInput, sanitizePriceInput,
  type ForeignCurrency, type Rates, type RatesPatch,
} from "@/lib/currency";

function RateInput({ code, value, onSave }: { code: ForeignCurrency; value: string | null; onSave: (next: string | null) => Promise<void> }) {
  const [text, setText] = useState(priceForInput(value));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const cancelled = useRef(false);
  useEffect(() => { setText(priceForInput(value)); }, [value]);

  async function commit() {
    if (cancelled.current) { cancelled.current = false; return; }
    const next = priceForApi(text);
    if ((next === null ? null : Number(next)) === (value === null ? null : Number(value))) { setText(priceForInput(value)); setError(""); return; }
    if (next !== null && Number(next) <= 0) { setError("Kur sıfırdan büyük olmalı."); return; }
    setBusy(true); setError("");
    try { await onSave(next); } catch (reason) { setError(getRequestErrorMessage(reason, "Kur kaydedilemedi.")); } finally { setBusy(false); }
  }

  return (
    <span className="relative inline-flex items-center gap-1.5 whitespace-nowrap">
      1 {CURRENCY_SYMBOL[code]} =
      <input value={text} inputMode="decimal" autoComplete="off" placeholder="yazın" disabled={busy}
        aria-label={`1 ${CURRENCY_NAME[code]} kaç Türk lirası`} aria-invalid={Boolean(error)}
        onChange={(event) => setText(sanitizePriceInput(event.target.value))}
        onBlur={() => { if (document.hasFocus()) void commit(); }}
        onKeyDown={(event) => {
          if (event.key === "Enter") { event.preventDefault(); event.currentTarget.blur(); }
          if (event.key === "Escape") { cancelled.current = true; setText(priceForInput(value)); setError(""); event.currentTarget.blur(); }
        }}
        className={cn("h-7 w-[4.5rem] rounded-md border bg-card px-2 text-right font-semibold tabular-nums text-foreground outline-none placeholder:font-normal focus:border-primary",
          error ? "border-destructive" : "border-border")} />
      ₺{busy && <Loader2 className="size-3.5 animate-spin" />}
      {error && <span role="alert" className="absolute right-0 top-full z-10 mt-1.5 rounded-md border border-red-200 bg-red-50 px-2 py-1 text-[11px] font-medium text-red-700">{error}</span>}
    </span>
  );
}

/**
 * Tek satırlık küçük kur alanı: yalnız kullanılan yabancı para birimleri görünür. Enter'a basınca ya da
 * alandan çıkınca kaydedilir, Esc vazgeçer. `onSave` verilmezse salt okunurdur.
 */
export function RateBar({ currencies, rates, label = "Kur", onSave, className }: {
  currencies: ForeignCurrency[]; rates: Rates; label?: string; onSave?: (patch: RatesPatch) => Promise<void>; className?: string;
}) {
  if (!currencies.length) return null;
  const missing = currencies.some((code) => rates[RATE_FIELD[code]] === null);
  return (
    <div className={cn("inline-flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border px-2.5 py-1 text-xs",
      missing ? "border-amber-400 bg-amber-50 text-amber-900" : "border-border bg-card text-foreground", className)}>
      <span className={missing ? undefined : "text-muted-foreground"}>{label}</span>
      {currencies.map((code) => {
        const value = rates[RATE_FIELD[code]];
        return onSave
          ? <RateInput key={code} code={code} value={value} onSave={(next) => onSave({ [RATE_FIELD[code]]: next })} />
          : <span key={code} className="whitespace-nowrap tabular-nums">1 {CURRENCY_SYMBOL[code]} = <b>{value === null ? "—" : priceForInput(value)}</b> ₺</span>;
      })}
    </div>
  );
}
