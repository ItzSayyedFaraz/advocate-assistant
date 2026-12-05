import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import i18n, { storeLanguage, type Language } from "../../i18n";
import { api } from "../../lib/api";
import { ME_KEY, useMe, useUpdateMe } from "../../lib/auth";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import type { Me } from "../../lib/types";
import { DeleteAccountCard, YourDataCard } from "../privacy/PrivacyCards";

function ProfileSection({ me }: { me: Me }) {
  const { t } = useTranslation();
  const update = useUpdateMe();
  const schema = z.object({ full_name: z.string().trim().min(2, t("validation.nameMin")), preferred_language: z.enum(["en", "mr", "hi"]) });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, formState: { errors, isDirty }, reset } = useForm<Values>({
    resolver: zodResolver(schema),
    values: { full_name: me.full_name, preferred_language: me.preferred_language },
  });
  const onSubmit = (v: Values) =>
    update.mutate(v, {
      onSuccess: (saved) => {
        reset({ full_name: saved.full_name, preferred_language: saved.preferred_language });
        if (saved.preferred_language !== "hi") {
          storeLanguage(saved.preferred_language as Language);
          void i18n.changeLanguage(saved.preferred_language);
        }
      },
      onError: (err) => applyFieldErrors(err, setError, ["full_name"]),
    });
  return (
    <Card title={t("account.profileSection")}>
      <form noValidate className="max-w-md space-y-4" onSubmit={(e) => void handleSubmit(onSubmit)(e)}>
        <TextField label={t("auth.fullName")} error={errors.full_name?.message} {...register("full_name")} />
        <TextField label={t("auth.email")} value={me.email} disabled readOnly hint={t("account.emailFixed")} />
        <SelectField label={t("account.language")} options={[
          { value: "en", label: "English" }, { value: "mr", label: "मराठी" },
        ]} {...register("preferred_language")} />
        {update.isSuccess && !isDirty ? <Alert tone="success">{t("common.saved")}</Alert> : null}
        {update.error ? <Alert tone="danger">{errorMessage(t, update.error)}</Alert> : null}
        <Button type="submit" disabled={update.isPending || !isDirty}>{t("common.save")}</Button>
      </form>
    </Card>
  );
}

function PasswordSection() {
  const { t } = useTranslation();
  const schema = z
    .object({ old_password: z.string().min(1, t("validation.required")), new_password: z.string().min(10, t("validation.passwordMin")), confirm: z.string() })
    .refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: t("validation.passwordsMatch") });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, reset, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema) });
  const change = useMutation({
    mutationFn: (v: Values) => api.post("/auth/password-change/", { old_password: v.old_password, new_password: v.new_password }),
  });
  return (
    <Card title={t("account.passwordSection")}>
      <form noValidate className="max-w-md space-y-4"
        onSubmit={(e) => void handleSubmit((v) => change.mutate(v, {
          onSuccess: () => reset({ old_password: "", new_password: "", confirm: "" }),
          onError: (err) => applyFieldErrors(err, setError, ["old_password", "new_password"]),
        }))(e)}>
        <TextField label={t("account.currentPassword")} type="password" autoComplete="current-password"
          error={errors.old_password?.message} {...register("old_password")} />
        <TextField label={t("auth.newPassword")} type="password" autoComplete="new-password" hint={t("auth.passwordHint")}
          error={errors.new_password?.message} {...register("new_password")} />
        <TextField label={t("auth.confirmPassword")} type="password" autoComplete="new-password"
          error={errors.confirm?.message} {...register("confirm")} />
        {change.isSuccess ? <Alert tone="success">{t("account.passwordChanged")}</Alert> : null}
        {change.error && !Object.keys(errors).length ? <Alert tone="danger">{errorMessage(t, change.error)}</Alert> : null}
        <Button type="submit" disabled={change.isPending}>{t("account.changePassword")}</Button>
      </form>
    </Card>
  );
}

function SessionsSection() {
  const { t } = useTranslation();
  const logoutAll = useMutation({ mutationFn: () => api.post("/auth/logout-all/") });
  return (
    <Card title={t("account.sessionsSection")}>
      <p className="mb-3 text-fg-muted">{t("account.sessionsBody")}</p>
      {logoutAll.isSuccess ? <Alert tone="success">{t("account.loggedOutOthers")}</Alert> : null}
      {logoutAll.error ? <Alert tone="danger">{errorMessage(t, logoutAll.error)}</Alert> : null}
      <Button variant="secondary" className="mt-3" disabled={logoutAll.isPending} onClick={() => logoutAll.mutate()}>
        {t("account.logoutOthers")}
      </Button>
    </Card>
  );
}

function RecoveryCodes({ codes }: { codes: string[] }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-2">
      <Alert tone="warning">{t("account.recoveryBody")}</Alert>
      <ul className="grid grid-cols-2 gap-1 font-mono text-sm sm:grid-cols-5">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
    </div>
  );
}

function TwoFactorSection({ me }: { me: Me }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [setup, setSetup] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const refreshMe = () => void qc.invalidateQueries({ queryKey: ME_KEY });
  const start = useMutation({ mutationFn: () => api.post<{ secret: string; qr_svg: string }>("/auth/2fa/setup/"), onSuccess: setSetup });
  const enable = useMutation({
    mutationFn: () => api.post<{ recovery_codes: string[] }>("/auth/2fa/enable/", { code }),
    onSuccess: (r) => { setCodes(r.recovery_codes); setSetup(null); setCode(""); refreshMe(); },
  });
  const disable = useMutation({
    mutationFn: () => api.post("/auth/2fa/disable/", { password, code }),
    onSuccess: () => { setPassword(""); setCode(""); setCodes(null); refreshMe(); },
  });
  const regenerate = useMutation({
    mutationFn: () => api.post<{ recovery_codes: string[] }>("/auth/2fa/recovery-codes/", { code }),
    onSuccess: (r) => { setCodes(r.recovery_codes); setCode(""); },
  });
  const anyError = start.error ?? enable.error ?? disable.error ?? regenerate.error;

  if (me.account_type === "client") return null;
  return (
    <Card title={t("account.twoFactorTitle")}
      actions={me.totp_enabled ? <Badge tone="success">{t("account.twoFactorOn")}</Badge> : <Badge>{t("account.twoFactorOff")}</Badge>}>
      <div className="max-w-xl space-y-4">
        <p className="text-fg-muted">{t("account.twoFactorIntro")}</p>
        {anyError ? <Alert tone="danger">{errorMessage(t, anyError)}</Alert> : null}
        {codes ? <RecoveryCodes codes={codes} /> : null}

        {!me.totp_enabled && !setup ? (
          <Button onClick={() => start.mutate()} disabled={start.isPending}>{t("account.twoFactorStart")}</Button>
        ) : null}

        {!me.totp_enabled && setup ? (
          <div className="space-y-3">
            <p>{t("account.twoFactorScan")}</p>
            <div className="w-fit rounded bg-white p-2" aria-hidden="true" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
            <p className="text-sm">{t("account.twoFactorSecret")} <code className="break-all font-mono">{setup.secret}</code></p>
            <TextField label={t("auth.otpCode")} inputMode="numeric" autoComplete="one-time-code" value={code}
              onChange={(e) => setCode(e.target.value)} />
            <Button onClick={() => enable.mutate()} disabled={enable.isPending || code.length < 6}>{t("account.twoFactorEnable")}</Button>
          </div>
        ) : null}

        {me.totp_enabled ? (
          <div className="space-y-3">
            <TextField label={t("auth.otpCode")} inputMode="numeric" autoComplete="one-time-code" value={code}
              onChange={(e) => setCode(e.target.value)} hint={t("account.twoFactorCodeHint")} />
            <Button variant="secondary" onClick={() => regenerate.mutate()} disabled={regenerate.isPending || code.length < 6}>
              {t("account.recoveryRegenerate")}
            </Button>
            <TextField label={t("account.currentPassword")} type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />
            <Button variant="secondary" onClick={() => disable.mutate()} disabled={disable.isPending || !password || code.length < 6}>
              {t("account.twoFactorDisable")}
            </Button>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

export function AccountPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  if (!me) return null;
  return (
    <div className="space-y-6">
      <PageHeader title={t("account.title")} />
      <ProfileSection me={me} />
      <PasswordSection />
      <TwoFactorSection me={me} />
      <SessionsSection />
      <YourDataCard />
      <DeleteAccountCard me={me} />
    </div>
  );
}
