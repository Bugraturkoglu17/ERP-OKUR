"use client";

import { cn } from "@/lib/utils";
import { CURRENCIES, CURRENCY_NAME, CURRENCY_SYMBOL, type Currency } from "@/lib/currency";

/** Fiyat kutusunun yanındaki küçük €, $, ₺ seçimi. */
export function CurrencySelect({ value, onChange, label, disabled, className }: {
  value: Currency; onChange: (value: Currency) => void; label: string; disabled?: boolean; className?: string;
}) {
  return (
    <select value={value} disabled={disabled} aria-label={label} onChange={(event) => onChange(event.target.value as Currency)}
      className={cn("cursor-pointer border-l border-border bg-muted px-1.5 font-semibold text-foreground outline-none focus-visible:bg-accent disabled:cursor-default", className)}>
      {CURRENCIES.map((code) => <option key={code} value={code} title={CURRENCY_NAME[code]}>{CURRENCY_SYMBOL[code]}</option>)}
    </select>
  );
}
