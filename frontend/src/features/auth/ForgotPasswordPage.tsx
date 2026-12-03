import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { AuthShell } from "./AuthShell";

export function ForgotPasswordPage() {
  const { t } = useTranslation();
  const schema = z.object({ email: z.email(t("validation.email")) });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema) });
  const request = useMutation({ mutationFn: (v: Values) => api.post("/auth/password-reset/", v) });

  return (
    <AuthShell title={t("auth.forgotTitle")}
      footer={<Link className="text-primary underline" to="/login">{t("auth.goToLogin")}</Link>}>
      {request.isSuccess ? (
        <Alert tone="success">{t("auth.emailSentGeneric")}</Alert>
      ) : (
        <form noValidate className="space-y-4" onSubmit={(e) => void handleSubmit((v) => request.mutate(v))(e)}>
          <p className="text-fg-muted">{t("auth.forgotBody")}</p>
          {request.error ? <Alert tone="danger">{errorMessage(t, request.error)}</Alert> : null}
          <TextField label={t("auth.email")} type="email" autoComplete="email" error={errors.email?.message}
            {...register("email")} />
          <Button type="submit" className="w-full" disabled={request.isPending}>{t("auth.sendResetLink")}</Button>
        </form>
      )}
    </AuthShell>
  );
}
