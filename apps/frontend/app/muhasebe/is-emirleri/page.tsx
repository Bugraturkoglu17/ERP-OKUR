"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AlertCircle, CalendarCheck2, ChevronRight, Filter, HardHat, Search, Store, UserRound, X } from "lucide-react";
import { InfoHint } from "@/components/ui/info-hint";
import { InvoiceBadge, InvoiceToggle } from "@/components/accounting/invoice-status";
import { formatServerDateTime } from "@/lib/utils";
import { useRefreshSignal } from "@/lib/refresh-signal";
import {
  formatTl, getAccountingWorkOrders,
  type AccountingWorkOrder, type InvoiceFilter,
} from "@/services/accounting";
import { Alert, AlertDescription } from "@/components/shadcn/alert";
import { Badge } from "@/components/shadcn/badge";
import { Button } from "@/components/shadcn/button";
import { Card, CardContent } from "@/components/shadcn/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/shadcn/empty";
import { Input } from "@/components/shadcn/input";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/shadcn/input-group";
import { Skeleton } from "@/components/shadcn/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/shadcn/tabs";

const TABS: { key: InvoiceFilter; label: string }[] = [
  { key: "pending", label: "Faturalanmadı" },
  { key: "invoiced", label: "Faturalandı" },
  { key: "all", label: "Tümü" },
];
const PAGE_SIZE = 50;

export default function AccountingWorkOrdersPage() {
  const [tab, setTab] = useState<InvoiceFilter>("pending");
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [items, setItems] = useState<AccountingWorkOrder[]>([]);
  const [counts, setCounts] = useState<Record<InvoiceFilter, number>>({ pending: 0, invoiced: 0, all: 0 });
  const [canMark, setCanMark] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const refreshSignal = useRefreshSignal();

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [query]);

  const pageQuery = useMemo(() => ({
    invoice: tab, q: debouncedQuery, date_from: dateFrom || undefined, date_to: dateTo || undefined, limit: PAGE_SIZE,
  }), [tab, debouncedQuery, dateFrom, dateTo]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    getAccountingWorkOrders(pageQuery)
      .then((data) => {
        if (!active) return;
        setItems(data.items);
        setCounts(data.counts);
        setCanMark(data.can_mark);
        setHasMore(data.items.length === PAGE_SIZE);
      })
      .catch(() => { if (active) setError("İş emirleri yüklenemedi. Lütfen tekrar deneyin."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [pageQuery, refreshSignal]);

  async function loadMore() {
    setLoadingMore(true);
    try {
      const data = await getAccountingWorkOrders({ ...pageQuery, offset: items.length });
      setItems((current) => [...current, ...data.items.filter((row) => !current.some((item) => item.id === row.id))]);
      setHasMore(data.items.length === PAGE_SIZE);
    } catch {
      setError("İş emirleri yüklenemedi. Lütfen tekrar deneyin.");
    } finally {
      setLoadingMore(false);
    }
  }

  /** İşaret değişince satır sekmeden çıkar (Tümü sekmesinde yerinde güncellenir) ve sayılar güncellenir. */
  function applyChange(updated: AccountingWorkOrder) {
    setItems((current) => tab === "all"
      ? current.map((item) => (item.id === updated.id ? updated : item))
      : current.filter((item) => item.id !== updated.id));
    setCounts((current) => updated.invoiced
      ? { ...current, pending: Math.max(0, current.pending - 1), invoiced: current.invoiced + 1 }
      : { ...current, pending: current.pending + 1, invoiced: Math.max(0, current.invoiced - 1) });
  }

  const hasFilters = Boolean(query || dateFrom || dateTo);

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-5">
      <header>
        <h1 className="text-2xl font-bold tracking-tight">
          Tamamlanan İş Emirleri
          <InfoHint text="Tamamlanan iş emirleri burada listelenir. Faturası kesilen işi “Faturalandı” ile işaretleyin; yanlış işaretlemeyi “Geri al” ile düzeltebilirsiniz. Kim ve ne zaman işaretlediği kaydedilir." />
        </h1>
      </header>

      <Tabs value={tab} onValueChange={(value) => setTab(value as InvoiceFilter)}>
        <TabsList className="grid h-auto w-full grid-cols-3" aria-label="Fatura durumu">
          {TABS.map((item) => (
            <TabsTrigger key={item.key} value={item.key} className="gap-1.5 py-2 text-xs sm:text-sm">
              {item.label}<span className="tabular-nums opacity-60">{counts[item.key]}</span>
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <Card>
        <CardContent className="flex flex-wrap items-center gap-2 p-3">
          <InputGroup className="min-w-[14rem] flex-1 !bg-card">
            <InputGroupAddon><Search /></InputGroupAddon>
            <InputGroupInput value={query} onChange={(event) => setQuery(event.target.value)} placeholder="İş, mağaza adı/kodu veya çalışan ara" aria-label="İş emri ara" />
          </InputGroup>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-xs text-muted-foreground">
              <span className="whitespace-nowrap">Tamamlanma</span>
              <Input type="date" value={dateFrom} max={dateTo || undefined} onChange={(event) => setDateFrom(event.target.value)} aria-label="Başlangıç tarihi" className="w-[9.5rem] bg-card" />
            </label>
            <span className="text-muted-foreground">–</span>
            <Input type="date" value={dateTo} min={dateFrom || undefined} onChange={(event) => setDateTo(event.target.value)} aria-label="Bitiş tarihi" className="w-[9.5rem] bg-card" />
            {hasFilters && (
              <Button variant="ghost" size="sm" onClick={() => { setQuery(""); setDateFrom(""); setDateTo(""); }}>
                <X data-icon="inline-start" />Temizle
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      {error && <Alert variant="destructive"><AlertCircle /><AlertDescription>{error}</AlertDescription></Alert>}

      {loading ? (
        <div className="flex flex-col gap-2" aria-busy="true">{Array.from({ length: 5 }).map((_, index) => <Skeleton key={index} className="h-24" />)}</div>
      ) : items.length === 0 ? (
        <Empty className="border">
          <EmptyHeader>
            <EmptyMedia variant="icon"><Filter /></EmptyMedia>
            <EmptyTitle>{tab === "pending" && !hasFilters ? "Faturalanmayı bekleyen iş yok" : "İş emri bulunamadı"}</EmptyTitle>
            <EmptyDescription>{hasFilters ? "Arama veya tarih aralığını değiştirerek tekrar deneyin." : "Tamamlanan iş emirleri burada görünür."}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <div className="flex flex-col gap-2">
          {items.map((order) => (
            <Card key={order.id} className="transition-colors hover:border-foreground/20">
              {/* Alan daralınca sağdaki tutar ve düğmeler alta iner (ekran genişliğine değil karta göre). */}
              <CardContent className="flex flex-wrap items-center gap-x-4 gap-y-3 p-4">
                <div className="min-w-[16rem] flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link href={`/muhasebe/is-emirleri/${order.id}`} className="truncate text-sm font-semibold hover:underline">{order.title}</Link>
                    <Badge variant="muted">{order.work_type_label}</Badge>
                    <InvoiceBadge invoicedAt={order.invoiced_at} invoicedBy={order.invoiced_by_name} compact={tab !== "invoiced"} />
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
                    <span className="flex min-w-0 flex-wrap items-center gap-x-1.5">
                      <Store className="size-3.5 shrink-0" />{order.store_name ?? "—"}
                      {order.store_code && <span className="font-mono opacity-70">{order.store_code}</span>}
                      {order.chain_name && <span className="opacity-70">· {order.chain_name}{order.subgroup_name ? ` · ${order.subgroup_name}` : ""}</span>}
                    </span>
                    {order.subcontractor_name
                      ? <span className="flex items-center gap-1.5"><HardHat className="size-3.5" />Taşeron: {order.subcontractor_name}</span>
                      : <span className="flex items-center gap-1.5"><UserRound className="size-3.5" />{order.assigned_to_name ?? "Atanmamış"}</span>}
                    <span className="flex items-center gap-1.5"><CalendarCheck2 className="size-3.5" />Tamamlandı: {formatServerDateTime(order.completed_at)}</span>
                  </div>
                </div>
                <div className="ml-auto flex shrink-0 items-center gap-3">
                  <div className="text-right">
                    <p className="text-[11px] text-muted-foreground">Malzeme satış</p>
                    {order.sale_total === null
                      ? <p className="text-sm font-semibold text-amber-700" title="Yönetici döviz kurunu girince TL tutar görünür.">Kur bekleniyor</p>
                      : <p className="text-sm font-bold tabular-nums">{formatTl(order.sale_total)}</p>}
                    {order.material_count_unpriced > 0 && <p className="text-[10px] text-amber-700">{order.material_count_unpriced} malzemenin fiyatı yok</p>}
                  </div>
                  {canMark && <InvoiceToggle order={order} onChange={applyChange} />}
                  <Button variant="outline" size="sm" asChild>
                    <Link href={`/muhasebe/is-emirleri/${order.id}`}>Detay<ChevronRight data-icon="inline-end" /></Link>
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
          {hasMore && (
            <Button variant="outline" className="self-center" onClick={() => void loadMore()} disabled={loadingMore}>
              {loadingMore ? "Yükleniyor…" : "Daha fazla göster"}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
