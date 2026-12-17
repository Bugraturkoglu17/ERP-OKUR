"use client";

import { ReceiptText, Wallet } from "lucide-react";
import { CorporateShell, type CorporateNavItem } from "@/components/layout/corporate-shell";

const NAV: CorporateNavItem[] = [
  { href: "/muhasebe/is-emirleri", label: "Tamamlanan İş Emirleri", icon: ReceiptText },
  { href: "/muhasebe/personel-hakedis", label: "Personel Hakediş", icon: Wallet },
];

export default function AccountingLayout({ children }: { children: React.ReactNode }) {
  return (
    <CorporateShell allowedRoles={["ACCOUNTING"]} brandTone="amber" title="Muhasebe Paneli" navItems={NAV} headerLabel="Muhasebe">
      {children}
    </CorporateShell>
  );
}
