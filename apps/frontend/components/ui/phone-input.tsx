"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { formatPhoneTyping, phoneDigits } from "@/lib/phone";

type PhoneInputProps = Omit<React.ComponentProps<"input">, "value" | "onChange" | "type"> & {
  /** Başında 0 olmadan rakamlar (5551112233). */
  value: string;
  onChange: (digits: string) => void;
};

/**
 * Telefon alanı: kullanıcı başında 0 olmadan yazar, alan (555) 111 22 33 olarak biçimlenir.
 * Başta sabit "0" gösterilir; dışarıya her zaman yalnız 10 haneye kadar rakam verilir.
 */
export const PhoneInput = React.forwardRef<HTMLInputElement, PhoneInputProps>(
  ({ value, onChange, className, placeholder = "(5xx) xxx xx xx", ...props }, ref) => (
    <div className="relative w-full">
      <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-muted-foreground tabular-nums">
        0
      </span>
      <input
        ref={ref}
        type="tel"
        inputMode="numeric"
        autoComplete="tel-national"
        value={formatPhoneTyping(value)}
        onChange={(event) => onChange(phoneDigits(event.target.value))}
        placeholder={placeholder}
        className={cn(
          "flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-base shadow-sm tabular-nums transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50 md:text-sm",
          className,
          "pl-7",
        )}
        {...props}
      />
    </div>
  ),
);
PhoneInput.displayName = "PhoneInput";
