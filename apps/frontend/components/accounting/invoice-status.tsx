"use client";

import { useState } from "react";
import { CheckCircle2, CircleDashed, Loader2, RotateCcw } from "lucide-react";
import { getRequestErrorMessage } from "@/lib/api";
import { formatServerDateTime } from "@/lib/utils";
import { setWorkOrderInvoiced, type AccountingWorkOrder } from "@/services/accounting";
import { Button } from "@/components/shadcn/button";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/shadcn/alert-dialog";

/** Fatura durumu rozeti: kim ve ne zaman işaretledi. */
export function InvoiceBadge({ invoicedAt, invoicedBy, compact = false }: { invoicedAt: string | null; invoicedBy: string | null; compact?: boolean }) {
  if (!invoicedAt) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        <CircleDashed className="size-3" />Faturalanmadı
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700"
      title={`${invoicedBy ?? "—"} · ${formatServerDateTime(invoicedAt)}`}>
      <CheckCircle2 className="size-3" />Faturalandı
      {!compact && <span className="font-normal text-emerald-700/80">· {invoicedBy ?? "—"} · {formatServerDateTime(invoicedAt)}</span>}
    </span>
  );
}

/** Muhasebenin "Faturalandı" işaret düğmesi; geri alma onay ister. */
export function InvoiceToggle({ order, onChange, size = "sm" }: {
  order: Pick<AccountingWorkOrder, "id" | "title" | "invoiced">;
  onChange: (updated: AccountingWorkOrder) => void;
  size?: "sm" | "default";
}) {
  const [busy, setBusy] = useState(false);
  const [confirmUndo, setConfirmUndo] = useState(false);
  const [error, setError] = useState("");

  async function apply(invoiced: boolean) {
    setBusy(true);
    setError("");
    try {
      onChange(await setWorkOrderInvoiced(order.id, invoiced));
    } catch (cause) {
      setError(getRequestErrorMessage(cause, "Fatura durumu kaydedilemedi."));
    } finally {
      setBusy(false);
      setConfirmUndo(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      {order.invoiced ? (
        <Button variant="outline" size={size} disabled={busy} onClick={() => setConfirmUndo(true)}>
          {busy ? <Loader2 className="animate-spin" data-icon="inline-start" /> : <RotateCcw data-icon="inline-start" />}Geri al
        </Button>
      ) : (
        <Button size={size} disabled={busy} onClick={() => void apply(true)} className="bg-emerald-600 text-white hover:bg-emerald-700">
          {busy ? <Loader2 className="animate-spin" data-icon="inline-start" /> : <CheckCircle2 data-icon="inline-start" />}Faturalandı
        </Button>
      )}
      {error && <p className="max-w-56 text-right text-[11px] text-red-600">{error}</p>}
      <AlertDialog open={confirmUndo} onOpenChange={(open) => { if (!busy) setConfirmUndo(open); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Faturalandı işareti geri alınsın mı?</AlertDialogTitle>
            <AlertDialogDescription>
              &quot;{order.title}&quot; yeniden Faturalanmadı listesine döner. Geri alma işlemi iş emri geçmişine kaydedilir.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={busy}>Vazgeç</AlertDialogCancel>
            <AlertDialogAction disabled={busy} onClick={(event) => { event.preventDefault(); void apply(false); }}>
              {busy && <Loader2 className="animate-spin" data-icon="inline-start" />}Geri al
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
