import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { AuthShell } from "./AuthShell";

export function SignupPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const schema = z
    .object({
      account_type: z.enum(["advocate", "client"]),
      full_name: z.string().trim().min(2, t("validation.nameMin")),
      email: z.email(t("validation.email")),
      password: z.string().min(10, t("validation.passwordMin")),
      confirm: z.string(),
    })
    .refine((v) => v.password === v.confirm, { path: ["confirm"], message: t("validation.passwordsMatch") });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { account_type: "advocate" },
  });
  const signup = useMutation({
    mutationFn: (v: Values) =>
      api.post("/auth/signup/", {
        email: v.email, password: v.password, full_name: v.full_name, account_type: v.account_type,
        preferred_language: i18n.resolvedLanguage ?? "en",
      }),
  });

  const onSubmit = (values: Values) =>
    signup.mutate(values, {
      onSuccess: () => void navigate("/check-email", { state: { email: values.email } }),
      onError: (error) => applyFieldErrors(error, setError, ["email", "password", "full_name"]),
    });

  return (
    <AuthShell
      title={t("auth.signupTitle")}
      footer={<>{t("auth.haveAccount")} <Link className="text-primary underline" to="/login">{t("nav.login")}</Link></>}
    >
      <form noValidate onSubmit={(e) => void handleSubmit(onSubmit)(e)} className="space-y-4">
        {signup.error ? <Alert tone="danger">{errorMessage(t, signup.error)}</Alert> : null}
        <SelectField label={t("auth.accountType")} error={errors.account_type?.message}
          options={[
            { value: "advocate", label: t("auth.accountTypes.advocate") },
            { value: "client", label: t("auth.accountTypes.client") },
          ]}
          {...register("account_type")} />
        <p className="text-xs text-fg-muted">{t("auth.teamSignupNote")}</p>
        <TextField label={t("auth.fullName")} autoComplete="name" error={errors.full_name?.message}
          {...register("full_name")} />
        <TextField label={t("auth.email")} type="email" autoComplete="email" error={errors.email?.message}
          {...register("email")} />
        <TextField label={t("auth.password")} type="password" autoComplete="new-password" hint={t("auth.passwordHint")}
          error={errors.password?.message} {...register("password")} />
        <TextField label={t("auth.confirmPassword")} type="password" autoComplete="new-password"
          error={errors.confirm?.message} {...register("confirm")} />
        <Button type="submit" className="w-full" disabled={signup.isPending}>
          {signup.isPending ? t("common.pleaseWait") : t("auth.signupButton")}
        </Button>
      </form>
    </AuthShell>
  );
}
