"use client";

import { FormEvent, useState } from "react";
import {
  BriefcaseBusiness,
  Eye,
  EyeOff,
  LockKeyhole,
  ReceiptText,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Alert, AlertDescription } from "@/components/shadcn/alert";
import { Badge } from "@/components/shadcn/badge";
import { Button } from "@/components/shadcn/button";
import { Field, FieldGroup, FieldLabel } from "@/components/shadcn/field";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "@/components/shadcn/input-group";
import { Spinner } from "@/components/shadcn/spinner";
import axios from "axios";
import { buildApiUrl } from "@/lib/api";
import { getTokenPayloadFromStorage } from "@/lib/auth";
import { AUTH_STORE_KEY } from "@/contexts/auth-context";
import {
  DEMO_ACCOUNTS,
  DEMO_MODE,
  demoLogin,
  type LoginTarget,
} from "@/lib/demo-auth";
import { OkurWordmark } from "@/components/brand/okur-wordmark";
import { brand } from "@/lib/brand";
import { resetLaunchIntro } from "@/lib/client-session";

const QUICK_LOGIN: Array<{
  target: LoginTarget;
  icon: typeof ShieldCheck;
  tone: string;
}> = [
  { target: "admin", icon: ShieldCheck, tone: "border-slate-800 bg-slate-950 text-white" },
  { target: "manager", icon: BriefcaseBusiness, tone: "border-red-100 bg-red-50 text-red-600" },
  { target: "user", icon: UserRound, tone: "border-amber-100 bg-amber-50 text-amber-700" },
  { target: "accounting", icon: ReceiptText, tone: "border-emerald-100 bg-emerald-50 text-emerald-700" },
];

function redirectByRole() {
  const payload = getTokenPayloadFromStorage();
  if (!payload) { window.location.href = "/login"; return; }
  const roles = payload.roles ?? [];
  if (roles.includes("platform_admin")) { window.location.href = "/admin/dashboard"; return; }
  if (roles.includes("manager")) { window.location.href = "/manager/dashboard"; return; }
  if (roles.includes("admin")) { window.location.href = "/manager/dashboard"; return; }
  if (roles.includes("muhasebe")) { window.location.href = "/muhasebe/is-emirleri"; return; }
  window.location.href = "/user/dashboard";
}

export default function LoginPage() {
  const [companyEmail, setCompanyEmail] = useState("");
  const [companyPassword, setCompanyPassword] = useState("");
  const [companyLoading, setCompanyLoading] = useState(false);
  const [companyError, setCompanyError] = useState("");
  const [quickLoading, setQuickLoading] = useState<LoginTarget | null>(null);
  const [showPassword, setShowPassword] = useState(false);

  const handleCompanyLogin = async (e: FormEvent) => {
    e.preventDefault();
    setCompanyLoading(true);
    setCompanyError("");
    try {
      const params = new URLSearchParams();
      params.append("username", companyEmail.trim().toLowerCase());
      params.append("password", companyPassword);
      const res = await axios.post<{ access_token: string; refresh_token?: string; force_password_change?: boolean }>(
        buildApiUrl("/auth/login"),
        params,
        { headers: { "Content-Type": "application/x-www-form-urlencoded" } }
      );
      localStorage.removeItem(AUTH_STORE_KEY);
      localStorage.setItem("token", res.data.access_token);
      if (res.data.refresh_token) localStorage.setItem("refresh_token", res.data.refresh_token);
      sessionStorage.removeItem("initial_login_id");
      sessionStorage.removeItem("initial_temporary_password");
      if (res.data.force_password_change) {
        sessionStorage.setItem("initial_login_id", companyEmail.trim());
        sessionStorage.setItem("initial_temporary_password", companyPassword);
        window.location.href = `/password-reset?email=${encodeURIComponent(companyEmail.trim())}`;
        return;
      }
      resetLaunchIntro();
      redirectByRole();
    } catch (err: any) {
      const detail = err.response?.data?.detail;
      setCompanyError(
        typeof detail === "string" ? detail : "Geçersiz e-posta veya şifre."
      );
      setCompanyLoading(false);
    }
  };

  const handleQuickLogin = async (target: LoginTarget) => {
    setQuickLoading(target);
    setCompanyError("");
    localStorage.removeItem(AUTH_STORE_KEY);
    const result = await demoLogin(target);
    if (!result.ok) {
      setCompanyError(result.error ?? "Giriş yapılamadı.");
      setQuickLoading(null);
      return;
    }
    resetLaunchIntro();
    redirectByRole();
  };

  return (
    <main className="grid min-h-dvh bg-white lg:grid-cols-[42fr_58fr]">
      {/* Sol panel: yalnızca marka. Metin yok. Sağ kenarda ince marka çizgisi. */}
      <section className="relative hidden items-center justify-center bg-[#0b1220] lg:flex">
        <OkurWordmark dark animated priority className="w-[19rem] xl:w-80" />
        <span aria-hidden="true" className="absolute inset-y-0 right-0 w-[3px] bg-gradient-to-b from-[#e0006f] to-[#7a0b5a]" />
      </section>

      <section className="relative flex min-h-dvh flex-col items-center justify-center px-5 pb-20 pt-10 sm:px-8">
        <div className={`w-full ${DEMO_MODE ? "max-w-xl" : "max-w-sm"}`}>
          <div className="mb-10 flex justify-center lg:hidden">
            <OkurWordmark animated priority className="w-52 max-w-full" />
          </div>

          <h1 className="mb-8 text-[26px] font-bold tracking-[-0.02em] text-slate-900">Giriş yap</h1>

          <form onSubmit={handleCompanyLogin}>
            <FieldGroup className="gap-5">
              {companyError && <Alert variant="destructive"><AlertDescription>{companyError}</AlertDescription></Alert>}
              <Field>
                <FieldLabel htmlFor="login-identity">Kullanıcı adı veya e-posta</FieldLabel>
                <InputGroup className="h-11">
                  <InputGroupAddon><UserRound /></InputGroupAddon>
                  <InputGroupInput id="login-identity" type="text" required autoComplete="username" value={companyEmail} onChange={(e) => setCompanyEmail(e.target.value)} placeholder="kullanici@firma.com" />
                </InputGroup>
              </Field>
              <Field>
                <FieldLabel htmlFor="login-password">Şifre</FieldLabel>
                <InputGroup className="h-11">
                  <InputGroupAddon><LockKeyhole /></InputGroupAddon>
                  <InputGroupInput id="login-password" type={showPassword ? "text" : "password"} required autoComplete="current-password" value={companyPassword} onChange={(e) => setCompanyPassword(e.target.value)} placeholder="••••••••" />
                  <InputGroupAddon align="inline-end">
                    <InputGroupButton size="icon-xs" onClick={() => setShowPassword((current) => !current)} aria-label={showPassword ? "Şifreyi gizle" : "Şifreyi göster"}>
                      {showPassword ? <EyeOff /> : <Eye />}
                    </InputGroupButton>
                  </InputGroupAddon>
                </InputGroup>
              </Field>
              <Button type="submit" size="lg" disabled={companyLoading} className="mt-1 h-11 w-full bg-[#14396b] text-white hover:bg-[#102e57]">
                {companyLoading && <Spinner data-icon="inline-start" />}
                {companyLoading ? "Giriş yapılıyor…" : "Giriş yap"}
              </Button>
            </FieldGroup>
          </form>

        {DEMO_MODE && (
          <aside className="mt-5 rounded-xl border border-amber-200/80 bg-amber-50/70 p-4">
            <div className="mb-3">
              <div className="mb-1 flex items-center gap-2">
                <h3 className="text-xs font-semibold">Test hesapları</h3>
                <Badge variant="warning">Geliştirme</Badge>
              </div>
              <p className="text-[11px] leading-4 text-muted-foreground">Yetki seviyesini seçerek doğrudan giriş yapın.</p>
            </div>

            <div className="grid gap-2 sm:grid-cols-2">
              {QUICK_LOGIN.map(({ target, icon: Icon, tone }) => {
                const account = DEMO_ACCOUNTS[target];
                const isLoading = quickLoading === target;
                return (
                  <Button
                    key={target}
                    type="button"
                    variant="outline"
                    onClick={() => handleQuickLogin(target)}
                    disabled={quickLoading !== null || companyLoading}
                    aria-label={`${account.label} ${account.description}`}
                    className="h-auto min-w-0 justify-start gap-2.5 bg-background p-2.5 text-left"
                  >
                    <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg border", tone)}>
                      {isLoading ? <Spinner /> : <Icon />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-xs font-semibold">{account.label}</span>
                      <span className="block truncate text-[10px] font-normal text-muted-foreground">{account.description}</span>
                    </span>
                  </Button>
                );
              })}
            </div>
          </aside>
        )}
        </div>
        <p className="absolute inset-x-0 bottom-7 text-center text-xs text-slate-400">
          © {new Date().getFullYear()} {brand("OKUR Teknik Soğutma", "ERP")}
        </p>
      </section>
    </main>
  );
}
