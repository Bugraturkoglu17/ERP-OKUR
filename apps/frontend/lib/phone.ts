// Türkiye telefon numaraları: veritabanında başında 0 olmadan 10 hane saklanır (5551112233).
// Ekranda kurumsal biçimde gösterilir: 0 (555) 111 22 33.

/** Girilen değerden yalnız rakamları alır; başındaki 0 / 90 / +90 atılır, en fazla 10 hane. */
export function phoneDigits(value: string | null | undefined): string {
  let digits = (value ?? "").replace(/\D/g, "");
  if (digits.length > 10 && digits.startsWith("90")) digits = digits.slice(2);
  digits = digits.replace(/^0+/, "");
  return digits.slice(0, 10);
}

/** Yazarken gösterilen hali: (555) 111 22 33 — eksik hanelerde de kademeli biçimlenir. */
export function formatPhoneTyping(digits: string): string {
  const d = phoneDigits(digits);
  if (!d) return "";
  if (d.length <= 3) return `(${d}`;
  const parts = [`(${d.slice(0, 3)})`, d.slice(3, 6), d.slice(6, 8), d.slice(8, 10)].filter(Boolean);
  return parts.join(" ");
}

/** Ekranda gösterim: 10 haneli numara "0 (555) 111 22 33"; tanınmayan değer olduğu gibi kalır. */
export function formatPhone(value: string | null | undefined): string {
  const raw = (value ?? "").trim();
  if (!raw) return "";
  const d = phoneDigits(raw);
  if (d.length !== 10 || raw.replace(/\D/g, "").length > 12) return raw;
  return `0 ${formatPhoneTyping(d)}`;
}

/** tel: bağlantısı için: +905551112233 */
export function phoneHref(value: string | null | undefined): string {
  const d = phoneDigits(value);
  return d.length === 10 ? `tel:+90${d}` : `tel:${(value ?? "").replace(/[^+\d]/g, "")}`;
}
