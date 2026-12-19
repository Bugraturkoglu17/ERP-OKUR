"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/shadcn/button";
import { labelForPath, previousPath, samePanel } from "@/lib/nav-history";

/**
 * Üst çubukta her ekranda aynı yerde duran "Geri" tuşu (18.12.2026). Kullanıcının uygulama içinde
 * geldiği sayfaya döner; gidilecek önceki sayfa yoksa (girişten sonraki ilk ekran, doğrudan açılan
 * bağlantı, başka panelden gelinmesi) soluk ve tıklanamaz olur. Yan menüdeki bölüm sayfalarında
 * (Genel Bakış, İş Emirleri, Personel Hakediş…) da soluktur: menü bölümleri arasında geri gidilmez;
 * geri yalnız bir bölümün içinde (ör. iş emri → İş Emirleri listesi) çalışır. Üst çubuk sabit olduğu için sayfa
 * kaydırılsa da görünür kalır.
 */
export function HeaderBackButton({ menuHrefs }: { menuHrefs: string[] }) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams().toString();
  const [prev, setPrev] = useState<{ path: string; immediate: boolean } | null>(null);

  useEffect(() => {
    const current = `${window.location.pathname}${window.location.search}`;
    const onMenuPage = menuHrefs.includes(window.location.pathname.replace(/\/$/, "") || "/");
    const found = onMenuPage ? null : previousPath(current);
    setPrev(found && samePanel(found.path, current) ? found : null);
  }, [pathname, search, menuHrefs]);

  const label = prev ? labelForPath(prev.path) : "";
  const hint = !prev ? "Geri gidilecek sayfa yok" : label === "Geri" ? "Geri" : `Geri: ${label}`;
  return (
    <Button
      variant="ghost" size="icon" className="size-8 shrink-0 lg:size-9"
      disabled={!prev}
      aria-label={prev ? hint : "Geri"}
      title={hint}
      onClick={() => {
        if (!prev) return;
        if (prev.immediate && window.history.length > 1) router.back();
        else router.push(prev.path);
      }}
    >
      <ArrowLeft />
    </Button>
  );
}
