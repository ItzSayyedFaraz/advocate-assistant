import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { AuthShell } from "./AuthShell";

export function ResetPasswordPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const schema = z
    .object({ new_password: z.string().min(10, t("validation.passwordMin")), confirm: z.string() })
    .refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: t("validation.passwordsMatch") });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema) });
  const reset = useMutation({
    mutationFn: (v: Values) =>
      api.post("/auth/password-reset/confirm/", {
        uid: params.get("uid") ?? "", token: params.get("token") ?? "", new_password: v.new_password,
      }),
  });

  return (
    <AuthShell title={t("auth.resetTitle")}>
      {reset.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">{t("auth.resetDone")}</Alert>
          <Link className="text-primary underline" to="/login">{t("auth.goToLogin")}</Link>
        </div>
      ) : (
        <form noValidate className="space-y-4"
          onSubmit={(e) => void handleSubmit((v) => reset.mutate(v, {
            onError: (err) => applyFieldErrors(err, setError, ["new_password"]),
          }))(e)}>
          {reset.error ? <Alert tone="danger">{errorMessage(t, reset.error)}</Alert> : null}
          <TextField label={t("auth.newPassword")} type="password" autoComplete="new-password"
            hint={t("auth.passwordHint")} error={errors.new_password?.message} {...register("new_password")} />
          <TextField label={t("auth.confirmPassword")} type="password" autoComplete="new-password"
            error={errors.confirm?.message} {...register("confirm")} />
          <Button type="submit" className="w-full" disabled={reset.isPending}>{t("auth.resetButton")}</Button>
        </form>
      )}
    </AuthShell>
  );
}
