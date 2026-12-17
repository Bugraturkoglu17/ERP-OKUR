"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { AlertCircle, Loader2, ReceiptText, Wallet } from "lucide-react";
import { BackLink } from "@/components/ui/back-link";
import { InvoiceBadge, InvoiceToggle } from "@/components/accounting/invoice-status";
import { MaterialPriceCard } from "@/components/work-order/material-price-card";
import { getRequestErrorMessage } from "@/lib/api";
import { formatServerDateTime } from "@/lib/utils";
import { formatTl, getAccountingWorkOrder, type AccountingDetail, type AccountingWorkOrder } from "@/services/accounting";
import { Alert, AlertDescription } from "@/components/shadcn/alert";
import { Badge } from "@/components/shadcn/badge";
import { Card, CardContent } from "@/components/shadcn/card";

function Info({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 break-words text-sm text-foreground">{value || "—"}</dd>
    </div>
  );
}

export default function AccountingWorkOrderDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<AccountingDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getAccountingWorkOrder(id)
      .then((res) => { if (active) setData(res); })
      .catch((cause) => { if (active) setError(getRequestErrorMessage(cause, "İş emri yüklenemedi.")); });
    return () => { active = false; };
  }, [id]);

  function applyChange(updated: AccountingWorkOrder) {
    setData((current) => current && { ...current, work_order: { ...current.work_order, ...updated } });
  }

  const back = (
    <div className="text-xs text-muted-foreground">
      <BackLink fallbackHref="/muhasebe/is-emirleri" fallbackLabel="Tamamlanan İş Emirleri" className="flex items-center gap-1 hover:text-foreground" />
    </div>
  );

  if (error) {
    return <div className="mx-auto flex max-w-5xl flex-col gap-4">{back}<Alert variant="destructive"><AlertCircle /><AlertDescription>{error}</AlertDescription></Alert></div>;
  }
  if (!data) {
    return <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" />İş emri yükleniyor</div>;
  }

  const wo = data.work_order;
  const place = [wo.city, wo.district].filter(Boolean).join(" / ");
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      {back}

      <Card>
        <CardContent className="flex flex-col gap-4 p-4 sm:p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h1 className="text-xl font-bold tracking-tight">{wo.title}</h1>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Badge variant="muted">{wo.work_type_label}</Badge>
                <Badge variant="success">{wo.status_label}</Badge>
                {wo.service_type_label && <Badge variant="info">{wo.service_type_label}</Badge>}
              </div>
            </div>
            <div className="flex flex-col items-start gap-2 rounded-xl border bg-muted/30 p-3 sm:items-end">
              <InvoiceBadge invoicedAt={wo.invoiced_at} invoicedBy={wo.invoiced_by_name} />
              {data.can_mark && <InvoiceToggle order={wo} onChange={applyChange} size="default" />}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-t pt-4 sm:grid-cols-3 lg:grid-cols-4">
            <Info label="Mağaza" value={<>{wo.store_name}{wo.store_code && <span className="ml-1 font-mono text-xs text-muted-foreground">{wo.store_code}</span>}</>} />
            <Info label="Zincir · Alt grup" value={[wo.chain_name, wo.subgroup_name].filter(Boolean).join(" · ")} />
            <Info label="Bölge" value={wo.region_name} />
            <Info label="İl / İlçe" value={place} />
            <Info label={wo.subcontractor_name ? "Taşeron" : "İşi yapan"} value={wo.subcontractor_name ?? wo.assigned_to_name} />
            <Info label="Oluşturulma" value={formatServerDateTime(wo.created_at)} />
            <Info label="Başlama" value={formatServerDateTime(wo.started_at)} />
            <Info label="Tamamlanma" value={formatServerDateTime(wo.completed_at)} />
          </dl>
          {(wo.description || wo.completion_notes) && (
            <dl className="grid gap-3 border-t pt-4 sm:grid-cols-2">
              {wo.description && <Info label="İş açıklaması" value={<span className="whitespace-pre-line">{wo.description}</span>} />}
              {wo.completion_notes && <Info label="Tamamlama notu" value={<span className="whitespace-pre-line">{wo.completion_notes}</span>} />}
            </dl>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-3 sm:grid-cols-3">
        {[
          ["Malzeme satış toplamı", formatTl(data.materials.totals.sale)],
          ["Malzeme alış toplamı", formatTl(data.materials.totals.purchase)],
          ["Personel ücreti toplamı", formatTl(data.personnel.total)],
        ].map(([label, value]) => (
          <div key={label} className="rounded-2xl border bg-card px-4 py-2.5">
            <p className="text-xs font-medium text-muted-foreground">{label}</p>
            <p className="text-lg font-bold tabular-nums">{value}</p>
          </div>
        ))}
      </div>

      {data.materials.lines.length > 0 ? (
        <MaterialPriceCard workOrderId={wo.id} refreshKey="" data={data.materials} readOnly />
      ) : (
        <section className="flex items-center gap-2 rounded-xl border border-dashed px-4 py-3 text-sm text-muted-foreground">
          <ReceiptText className="size-4" />Bu işte malzeme kullanılmadı.
        </section>
      )}

      <section className="rounded-xl border border-violet-200 bg-violet-50/40 p-3 sm:p-4">
        <div className="flex items-center gap-2">
          <Wallet className="size-4 text-violet-700" />
          <h2 className="text-sm font-bold">Personel Ücreti</h2>
          <span className="text-xs text-muted-foreground">Yönetici girer</span>
        </div>
        {data.personnel.entries.length ? (
          <div className="mt-2 overflow-x-auto rounded-lg border bg-card">
            <table className="w-full min-w-[420px] text-sm">
              <thead className="bg-muted/50 text-left text-[11px] font-semibold text-muted-foreground">
                <tr><th className="px-3 py-2">Personel</th><th className="px-3 py-2">Açıklama</th><th className="px-3 py-2 text-right">Ücret</th></tr>
              </thead>
              <tbody className="divide-y">
                {data.personnel.entries.map((entry) => (
                  <tr key={entry.key}>
                    <td className="px-3 py-2 font-semibold">
                      {entry.name}
                      {entry.kind === "worker" && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">Hesapsız</span>}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">{entry.note ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-semibold tabular-nums">{formatTl(entry.amount)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t-2 bg-muted/30 font-bold">
                <tr><td className="px-3 py-2" colSpan={2}>Toplam</td><td className="px-3 py-2 text-right tabular-nums">{formatTl(data.personnel.total)}</td></tr>
              </tfoot>
            </table>
          </div>
        ) : (
          <p className="mt-2 text-sm text-muted-foreground">Bu işe personel ücreti girilmemiş.</p>
        )}
      </section>
    </div>
  );
}
