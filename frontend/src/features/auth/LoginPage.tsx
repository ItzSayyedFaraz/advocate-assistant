import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router";
import { z } from "zod";

import { Alert } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { ApiError } from "../../lib/api";
import { useLogin } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { AuthShell } from "./AuthShell";

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const login = useLogin();
  const [needOtp, setNeedOtp] = useState(false);
  const schema = z.object({
    email: z.email(t("validation.email")),
    password: z.string().min(1, t("validation.required")),
    otp_code: z.string().optional(),
  });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema) });
  const from = (location.state as { from?: string } | null)?.from ?? "/app";

  const onSubmit = (values: Values) =>
    login.mutate(
      { email: values.email, password: values.password, ...(values.otp_code ? { otp_code: values.otp_code } : {}) },
      {
        onSuccess: () => void navigate(from, { replace: true }),
        onError: (error) => {
          if (error instanceof ApiError && (error.code === "otp_required" || error.code === "otp_invalid")) {
            setNeedOtp(true);
          }
        },
      },
    );

  const showError = login.error && !(login.error instanceof ApiError && login.error.code === "otp_required");
  const notVerified = login.error instanceof ApiError && login.error.code === "email_not_verified";

  return (
    <AuthShell
      title={t("auth.loginTitle")}
      footer={<>{t("auth.noAccount")} <Link className="text-primary underline" to="/signup">{t("nav.signup")}</Link></>}
    >
      <form noValidate onSubmit={(e) => void handleSubmit(onSubmit)(e)} className="space-y-4">
        {showError ? (
          <Alert tone="danger">
            {errorMessage(t, login.error)}{" "}
            {notVerified ? <Link className="underline" to="/check-email">{t("auth.resendLink")}</Link> : null}
          </Alert>
        ) : null}
        <TextField label={t("auth.email")} type="email" autoComplete="email" error={errors.email?.message}
          {...register("email")} />
        <TextField label={t("auth.password")} type="password" autoComplete="current-password"
          error={errors.password?.message} {...register("password")} />
        {needOtp ? (
          <TextField label={t("auth.otpCode")} inputMode="numeric" autoComplete="one-time-code" autoFocus
            hint={t("auth.otpHint")} {...register("otp_code")} />
        ) : null}
        <Button type="submit" className="w-full" disabled={login.isPending}>
          {login.isPending ? t("common.pleaseWait") : t("auth.loginButton")}
        </Button>
        <p className="text-center text-sm">
          <Link className="text-primary underline" to="/forgot-password">{t("auth.forgotLink")}</Link>
        </p>
      </form>
    </AuthShell>
  );
}
