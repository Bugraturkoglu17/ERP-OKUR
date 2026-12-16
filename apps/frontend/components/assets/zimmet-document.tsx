"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

/* eslint-disable @next/next/no-img-element */

export type ZimmetProfile = {
  position: string | null; department: string | null; phone: string | null; hire_date: string | null; depot_name: string | null;
};
export type ZimmetRow = {
  id: string; item_code: string; item_name: string; unit: string; serial_no: string | null; quantity: number;
  assigned_on: string; returned_on: string | null;
};

const PINK = "#E5007D";
const COMPANY = {
  name: "OKUR TEKNİK SOĞUTMA SAN. TİC. LTD. ŞTİ.",
  lines: [
    "Gersan Sanayi Sitesi 2307. Sokak No.:31 06370 Batıkent-ANKARA/TÜRKİYE",
    "OSTİM V.D. 639 042 3852 - TİCARET SİCİL NO.: 555666",
    "MERSİS NO.: 1245 000 009456654",
  ],
};
const PLEDGES = [
  "Yukarıda dökümü yapılan demirbaşları eksiksiz ve çalışır durumda teslim aldım.",
  "Demirbaşları yalnızca şirket işlerinde kullanacağımı, özenle koruyacağımı ve şirketin izni olmadan başkasına vermeyeceğimi kabul ederim.",
  "Kayıp, çalınma, hasar ya da arıza durumunu en geç 24 saat içinde amirime bildireceğim.",
  "Kusurum ya da ihmalim sonucu oluşan kayıp ve hasarlardan yürürlükteki mevzuat çerçevesinde sorumlu olduğumu biliyorum.",
  "İşten ayrılmam ya da şirketin talep etmesi halinde demirbaşları eksiksiz ve çalışır durumda iade edeceğim.",
];
const MIN_ROWS = 8;
const ONE_PAGE_ROWS = 14;
const BLANK = "................................";

/** "2026-12-14" → "14.12.2026" */
export const trDate = (iso: string | null) => (iso ? iso.slice(0, 10).split("-").reverse().join(".") : "");
const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
export type ZimmetDocProps = {
  name: string; profile: ZimmetProfile; rows: ZimmetRow[];
  /** OKRZ-AAYY-0001; Yazdır'a basınca sunucudan alınır, önizlemede henüz yoksa boştur. */
  formNo?: string | null;
  /** Numaranın verildiği gün; aynı numarayla yeniden yazdırılınca tarih de aynı kalır. */
  issuedOn?: string | null;
};

/** A4 "Personel Zimmet Listesi ve Taahhütnamesi" belgesi (önizleme ve yazdırma aynı bileşeni kullanır). */
export function ZimmetDocument({ name, profile, rows, formNo, issuedOn }: ZimmetDocProps) {
  const printDate = issuedOn ?? todayIso();
  const active = rows.filter((r) => !r.returned_on);
  const returned = rows.length - active.length;
  const activeQty = active.reduce((s, r) => s + r.quantity, 0);
  const padded = Math.max(0, MIN_ROWS - rows.length);
  const cell = "border-b border-r border-[#e5e7eb] px-2 py-[7px] last:border-r-0";

  const info: [string, string | null][] = [
    ["Adı soyadı", name], ["Görevi", profile.position],
    ["Departmanı", profile.department], ["Telefonu", profile.phone],
    ["İşe giriş tarihi", trDate(profile.hire_date)], ["Çıkış deposu", profile.depot_name],
  ];

  return (
    <div className="zimmet-doc mx-auto flex min-h-[270mm] w-[186mm] flex-col bg-white text-[10.5px] leading-snug text-[#1f2937]"
      style={{ fontFamily: "Arial, Helvetica, sans-serif" }}>
      <header className="flex items-start justify-between pb-3" style={{ borderBottom: `3px solid ${PINK}` }}>
        <img src="/branding/okur-wordmark.png" alt="OKUR Teknik Soğutma" className="h-[22mm] w-auto object-contain" />
        <div className="pt-2 text-right">
          <p className="text-[11px] font-bold text-[#111827]">{COMPANY.name}</p>
          {COMPANY.lines.map((l) => <p key={l} className="text-[8.5px] text-[#4b5563]">{l}</p>)}
        </div>
      </header>

      <h1 className="mt-5 text-center text-[17px] font-bold tracking-wide text-[#111827]">PERSONEL ZİMMET LİSTESİ VE TAAHHÜTNAMESİ</h1>
      <div className="mt-3 flex justify-between text-[10px] text-[#4b5563]">
        <span>Form no: {formNo ?? <i className="text-[#9ca3af]">yazdırınca verilir</i>}</span><span>Tarih: {trDate(printDate)}</span>
      </div>

      <section className="mt-2 rounded-[3px] border border-[#d1d5db] bg-[#f9fafb] px-4 py-3">
        <p className="mb-2 text-[9.5px] font-bold" style={{ color: PINK }}>TESLİM ALAN PERSONEL</p>
        <div className="grid grid-cols-2 gap-x-10 gap-y-1.5">
          {info.map(([label, value]) => (
            <div key={label} className="grid grid-cols-[34mm_1fr] items-baseline">
              <span className="text-[#6b7280]">{label}</span>
              <span className={value ? "font-bold text-[#111827]" : "text-[#9ca3af]"}>{value || BLANK}</span>
            </div>
          ))}
        </div>
      </section>

      <table className="mt-5 w-full border-collapse text-[10px]" style={{ tableLayout: "fixed" }}>
        <colgroup>
          <col style={{ width: "8%" }} /><col style={{ width: "11%" }} /><col style={{ width: "29%" }} /><col style={{ width: "14%" }} />
          <col style={{ width: "7%" }} /><col style={{ width: "8%" }} /><col style={{ width: "12%" }} /><col style={{ width: "11%" }} />
        </colgroup>
        <thead>
          <tr className="text-[9.5px] font-bold text-white" style={{ background: "#262626", WebkitPrintColorAdjust: "exact", printColorAdjust: "exact" }}>
            {["Sıra", "Stok / D. no", "Demirbaş adı", "Seri no", "Adet", "Birim", "Zimmet tarihi", "İade tarihi"].map((h) => (
              <th key={h} className="px-2 py-2 text-center">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const back = Boolean(r.returned_on);
            return (
              <tr key={r.id} className={back ? "text-[#9ca3af]" : ""} style={{ background: i % 2 ? "#fafafa" : "white", breakInside: "avoid" }}>
                <td className={`${cell} text-center`}>{i + 1}</td>
                <td className={`${cell} text-center`}>{r.item_code}</td>
                <td className={`${cell} font-bold ${back ? "" : "text-[#111827]"}`}>
                  {r.item_name}
                  {back && <span className="ml-1 whitespace-nowrap text-[8px] font-bold" style={{ color: PINK }}>· İADE EDİLDİ</span>}
                </td>
                <td className={`${cell} text-center`}>{r.serial_no ?? ""}</td>
                <td className={`${cell} text-center`}>{r.quantity}</td>
                <td className={`${cell} text-center`}>{r.unit}</td>
                <td className={`${cell} text-center`}>{trDate(r.assigned_on)}</td>
                <td className={`${cell} text-center ${back ? "font-bold text-[#374151]" : ""}`}>{trDate(r.returned_on)}</td>
              </tr>
            );
          })}
          {Array.from({ length: padded }, (_, i) => (
            <tr key={`pad-${i}`} style={{ background: (rows.length + i) % 2 ? "#fafafa" : "white" }}>
              {Array.from({ length: 8 }, (_, j) => <td key={j} className={`${cell} h-[26px]`} />)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1.5 border-t-2 border-[#9ca3af] pt-1.5 text-right text-[10px] font-bold text-[#111827]">
        Zimmette: {active.length} kalem · {activeQty} adet
        {returned > 0 && <span className="text-[#6b7280]"> · İade edilen: {returned} kalem</span>}
      </p>

      <section className="mt-4" style={{ breakInside: "avoid" }}>
        <p className="mb-1.5 text-[10px] font-bold" style={{ color: PINK }}>PERSONEL TAAHHÜDÜ</p>
        <ol className="space-y-1 text-[9.5px]">
          {PLEDGES.map((p, i) => <li key={i}><b className="mr-1.5">{i + 1}.</b>{p}</li>)}
        </ol>
      </section>

      <div className="min-h-6 flex-1" />

      <section className="mt-6 grid grid-cols-3 gap-3" style={{ breakInside: "avoid" }}>
        {[["TESLİM EDEN", "Depo sorumlusu", ""], ["TESLİM ALAN", "Personel", name], ["ONAYLAYAN", "Yönetici", ""]].map(([title, role, who]) => (
          <div key={title} className="rounded-[3px] border border-[#d1d5db]">
            <p className="border-b border-[#e5e7eb] bg-[#f3f4f6] py-1.5 text-center text-[10px] font-bold text-[#111827]"
              style={{ WebkitPrintColorAdjust: "exact", printColorAdjust: "exact" }}>{title}</p>
            <div className="space-y-2.5 px-3 pb-4 pt-2 text-[9.5px] text-[#6b7280]">
              <p className="text-center">{role}</p>
              <p>Ad soyad: {who && <b className="ml-3 text-[#111827]">{who}</b>}</p>
              <p>Tarih:</p>
              <p>İmza:</p>
            </div>
          </div>
        ))}
      </section>
      <footer className="mt-4 flex justify-between text-[8.5px] text-[#6b7280]">
        <span>Bu tutanak iki nüsha düzenlenmiştir; bir nüshası personelde, bir nüshası şirkette kalır.</span>
        {rows.length <= ONE_PAGE_ROWS && <span>Sayfa 1 / 1</span>}
      </footer>
    </div>
  );
}

/** Belgeyi body altına koyar; yazdırırken sayfadaki her şeyi gizleyip yalnız belgeyi basar. */
export function ZimmetPrintRoot(props: ZimmetDocProps) {
  const [host, setHost] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const el = document.createElement("div");
    el.id = "zimmet-print-root";
    document.body.appendChild(el);
    setHost(el);
    return () => { el.remove(); };
  }, []);
  if (!host) return null;
  return createPortal(
    <>
      <style>{`
        #zimmet-print-root { display: none; }
        @media print {
          @page { size: A4; margin: 12mm; }
          html, body { background: #fff !important; }
          body > *:not(#zimmet-print-root) { display: none !important; }
          #zimmet-print-root { display: block !important; }
          #zimmet-print-root * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
        }
      `}</style>
      <ZimmetDocument {...props} />
    </>,
    host,
  );
}
