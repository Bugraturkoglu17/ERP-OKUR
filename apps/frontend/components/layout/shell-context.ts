"use client";

import { createContext, useContext } from "react";

/** Sayfa kurumsal kabuğun (üst çubukta sabit geri tuşu olan) içinde mi çiziliyor? */
export const CorporateShellContext = createContext(false);

export function useInCorporateShell() {
  return useContext(CorporateShellContext);
}
