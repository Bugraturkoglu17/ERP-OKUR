/** Malzeme fiyatlarının para birimi. Birim fiyat kendi para biriminde, toplamlar TL gösterilir. */
export type Currency = "EUR" | "USD" | "TRY";
export type ForeignCurrency = Exclude<Currency, "TRY">;
export const CURRENCIES: Currency[] = ["EUR", "USD", "TRY"];
export const DEFAULT_CURRENCY: Currency = "EUR";
export const CURRENCY_SYMBOL: Record<Currency, string> = { EUR: "€", USD: "$", TRY: "₺" };
export const CURRENCY_NAME: Record<Currency, string> = { EUR: "Euro", USD: "Dolar", TRY: "Türk lirası" };

/** İş emrine ya da projeye elle yazılan kur: 1 € / 1 $ kaç ₺. */
export type Rates = { eur_rate: string | null; usd_rate: string | null };
export type RatesPatch = Partial<Rates>;
export const RATE_FIELD: Record<ForeignCurrency, keyof Rates> = { EUR: "eur_rate", USD: "usd_rate" };
export const MISSING_RATE_TEXT = "Kur girin";

type Amount = string | number | null | undefined;

/** Birim fiyat, para birimi işaretiyle: "€9,945". */
export const priceText = (value: Amount, currency?: Currency | null) =>
  value === null || value === undefined || value === ""
    ? "—"
    : `${CURRENCY_SYMBOL[currency ?? DEFAULT_CURRENCY]}${Number(value).toLocaleString("tr-TR", { maximumFractionDigits: 4 })}`;

/**
 * Birim fiyat girişi: son ayraç ondalık sayılır, öncekiler (binlik) atılır; en fazla 4 ondalık
 * (sunucu Numeric(14,4) tutar). "1.250,50" → "1250,50", "27.183" → "27,183".
 */
export const sanitizePriceInput = (raw: string) => {
  const cleaned = raw.replace(/[^0-9.,]/g, "");
  const separator = Math.max(cleaned.lastIndexOf(","), cleaned.lastIndexOf("."));
  if (separator === -1) return cleaned.slice(0, 10);
  const whole = cleaned.slice(0, separator).replace(/[.,]/g, "").slice(0, 10);
  return `${whole},${cleaned.slice(separator + 1).slice(0, 4)}`;
};
/** Boşsa null (fiyat yok), değilse API için noktalı değer. */
export const priceForApi = (raw: string) => {
  const value = Number(raw.trim().replace(",", "."));
  return raw.replace(/[.,]/g, "").trim() && Number.isFinite(value) ? String(value) : null;
};
export const priceForInput = (value?: string | null) =>
  value ? Number(value).toLocaleString("tr-TR", { maximumFractionDigits: 4, useGrouping: false }) : "";
