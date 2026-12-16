"use client";

import { useState } from "react";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/shadcn/popover";
import { cn } from "@/lib/utils";

export const MONTH_NAMES = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const SHORT = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];

const parse = (value: string) => { const [y, m] = value.split("-").map(Number); return { year: y, month: m - 1 }; };
const format = (year: number, month: number) => `${year}-${String(month + 1).padStart(2, "0")}`;
const today = () => { const d = new Date(); return { year: d.getFullYear(), month: d.getMonth() }; };

/** Ay + yıl seçici (YYYY-AA). Yıl başlığına tıklayınca yıl listesi açılır. */
export function MonthPicker({ value, onChange, className }: { value: string; onChange: (value: string) => void; className?: string }) {
  const selected = parse(value);
  const now = today();
  const [open, setOpen] = useState(false);
  const [viewYear, setViewYear] = useState(selected.year);
  const [mode, setMode] = useState<"months" | "years">("months");
  const decadeStart = Math.floor(viewYear / 12) * 12;

  const shift = (delta: number) => {
    const d = new Date(selected.year, selected.month + delta, 1);
    onChange(format(d.getFullYear(), d.getMonth()));
  };
  const pick = (year: number, month: number) => { onChange(format(year, month)); setOpen(false); };

  return (
    <div className={cn("flex items-center gap-1 rounded-xl border border-slate-200 bg-white p-1 shadow-sm", className)}>
      <button type="button" onClick={() => shift(-1)} aria-label="Önceki ay"
        className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900">
        <ChevronLeft className="h-4 w-4" />
      </button>
      <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) { setViewYear(selected.year); setMode("months"); } }}>
        <PopoverTrigger asChild>
          <button type="button" aria-label="Ay seç"
            className="flex min-w-[150px] items-center justify-center gap-2 rounded-lg px-3 py-1.5 text-sm font-semibold text-slate-800 transition-colors hover:bg-slate-100 data-[state=open]:bg-blue-50 data-[state=open]:text-blue-700">
            <CalendarDays className="h-4 w-4 text-blue-600" />
            {MONTH_NAMES[selected.month]} {selected.year}
            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
          </button>
        </PopoverTrigger>
        <PopoverContent align="end" sideOffset={8} className="w-72 rounded-2xl border-slate-200 bg-white p-3 shadow-xl">
          <div className="mb-2 flex items-center justify-between">
            <button type="button" aria-label={mode === "months" ? "Önceki yıl" : "Önceki yıllar"}
              onClick={() => setViewYear((y) => y - (mode === "months" ? 1 : 12))}
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><ChevronLeft className="h-4 w-4" /></button>
            <button type="button" onClick={() => setMode((m) => (m === "months" ? "years" : "months"))}
              aria-label="Yıl seç"
              className="flex items-center gap-1 rounded-lg px-3 py-1 text-sm font-bold text-slate-900 hover:bg-slate-100">
              {mode === "months" ? viewYear : `${decadeStart} – ${decadeStart + 11}`}
              <ChevronDown className={cn("h-3.5 w-3.5 text-slate-400 transition-transform", mode === "years" && "rotate-180")} />
            </button>
            <button type="button" aria-label={mode === "months" ? "Sonraki yıl" : "Sonraki yıllar"}
              onClick={() => setViewYear((y) => y + (mode === "months" ? 1 : 12))}
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><ChevronRight className="h-4 w-4" /></button>
          </div>

          <div className="grid grid-cols-3 gap-1.5">
            {mode === "months"
              ? SHORT.map((label, m) => {
                  const isSelected = viewYear === selected.year && m === selected.month;
                  const isCurrent = viewYear === now.year && m === now.month;
                  return (
                    <button key={label} type="button" onClick={() => pick(viewYear, m)} aria-label={`${MONTH_NAMES[m]} ${viewYear}`}
                      className={cn(
                        "rounded-lg py-2.5 text-sm font-medium transition-colors",
                        isSelected ? "bg-blue-600 text-white shadow-sm" : "text-slate-700 hover:bg-slate-100",
                        !isSelected && isCurrent && "ring-1 ring-inset ring-blue-300 text-blue-700",
                      )}>
                      {label}
                    </button>
                  );
                })
              : Array.from({ length: 12 }, (_, i) => decadeStart + i).map((y) => (
                  <button key={y} type="button" onClick={() => { setViewYear(y); setMode("months"); }}
                    className={cn(
                      "rounded-lg py-2.5 text-sm font-medium tabular-nums transition-colors",
                      y === selected.year ? "bg-blue-600 text-white shadow-sm" : "text-slate-700 hover:bg-slate-100",
                      y !== selected.year && y === now.year && "ring-1 ring-inset ring-blue-300 text-blue-700",
                    )}>
                    {y}
                  </button>
                ))}
          </div>

          <div className="mt-3 flex justify-end border-t border-slate-100 pt-2">
            <button type="button" onClick={() => pick(now.year, now.month)}
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-50">Bu ay</button>
          </div>
        </PopoverContent>
      </Popover>
      <button type="button" onClick={() => shift(1)} aria-label="Sonraki ay"
        className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900">
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}
