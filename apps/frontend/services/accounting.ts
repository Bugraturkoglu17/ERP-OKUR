import { apiGet, apiPost } from "@/lib/api";
import type { MaterialPriceView } from "@/components/work-order/material-price-card";

export type InvoiceFilter = "pending" | "invoiced" | "all";

export type AccountingWorkOrder = {
  id: string;
  title: string;
  work_type_label: string;
  store_name: string | null;
  store_code: string | null;
  chain_name: string | null;
  subgroup_name: string | null;
  assigned_to_name: string | null;
  subcontractor_name: string | null;
  completed_at: string | null;
  invoiced: boolean;
  invoiced_at: string | null;
  invoiced_by_name: string | null;
  /** TL satış toplamı; yönetici iş emrine ya da projeye kur yazmadıysa null. */
  sale_total: string | null;
  material_count_unpriced: number;
};

export type AccountingList = {
  items: AccountingWorkOrder[];
  counts: Record<InvoiceFilter, number>;
  can_mark: boolean;
};

export type AccountingDetail = {
  work_order: AccountingWorkOrder & {
    description: string | null;
    completion_notes: string | null;
    status_label: string;
    service_type_label: string | null;
    region_name: string | null;
    city: string | null;
    district: string | null;
    created_at: string;
    started_at: string | null;
  };
  materials: MaterialPriceView;
  personnel: {
    entries: { key: string; kind: "user" | "worker"; name: string; amount: string; note: string | null }[];
    total: string;
    history: unknown[];
  };
  can_mark: boolean;
};

export type AccountingQuery = { invoice: InvoiceFilter; q?: string; date_from?: string; date_to?: string; limit?: number; offset?: number };

export function getAccountingWorkOrders(query: AccountingQuery) {
  const params: Record<string, string | number> = { invoice: query.invoice, limit: query.limit ?? 50, offset: query.offset ?? 0 };
  if (query.q) params.q = query.q;
  if (query.date_from) params.date_from = query.date_from;
  if (query.date_to) params.date_to = query.date_to;
  return apiGet<AccountingList>("/accounting/work-orders", params);
}

export function getAccountingWorkOrder(id: string) {
  return apiGet<AccountingDetail>(`/accounting/work-orders/${id}`);
}

export function setWorkOrderInvoiced(id: string, invoiced: boolean) {
  return apiPost<AccountingWorkOrder>(`/accounting/work-orders/${id}/invoice`, { invoiced });
}

export const formatTl = (value: string | number | null | undefined) =>
  value === null || value === undefined || value === ""
    ? "—"
    : `${Number(value).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`;
