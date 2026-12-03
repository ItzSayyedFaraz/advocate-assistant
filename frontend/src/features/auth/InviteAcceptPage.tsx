import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { switchSession, useMe } from "../../lib/auth";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import type { Me } from "../../lib/types";
import { AuthShell } from "./AuthShell";

interface InviteInfo {
  chamber_name: string;
  invited_by_name: string;
  email: string;
  full_name: string;
  role: "junior" | "staff";
  account_exists: boolean;
}

export function InviteAcceptPage() {
  const { t, i18n } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const info = useQuery({
    queryKey: ["invite", token],
    queryFn: () => api.post<InviteInfo>("/invites/lookup/", { token }),
    enabled: Boolean(token),
    retry: false,
  });
  const schema = z.object({
    full_name: z.string().trim().min(2, t("validation.nameMin")),
    password: z.string().min(10, t("validation.passwordMin")),
  });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    values: { full_name: info.data?.full_name ?? "", password: "" },
  });
  const accept = useMutation({
    mutationFn: (body: Partial<Values>) =>
      api.post<Me>("/invites/accept/", { token, preferred_language: i18n.resolvedLanguage, ...body }),
    onSuccess: (user) => {
      switchSession(qc, user);
      void navigate("/app", { replace: true });
    },
  });

  if (!token) return <AuthShell title={t("invite.title")}><Alert tone="danger">{t("errors.invalid_token")}</Alert></AuthShell>;
  if (info.isPending || me.isPending) return <AuthShell title={t("invite.title")}><LoadingState label={t("common.loading")} /></AuthShell>;
  if (info.isError) {
    return (
      <AuthShell title={t("invite.title")}>
        <ErrorState message={errorMessage(t, info.error)} />
      </AuthShell>
    );
  }

  const invite = info.data;
  const user = me.data;
  const roleLabel = t(`roles.${invite.role}`);

  return (
    <AuthShell title={t("invite.title")}>
      <p className="mb-4">
        {t("invite.summary", { inviter: invite.invited_by_name, chamber: invite.chamber_name, role: roleLabel })}
      </p>
      {accept.error ? <Alert tone="danger">{errorMessage(t, accept.error)}</Alert> : null}

      {user ? (
        user.email === invite.email ? (
          <Button className="mt-4 w-full" disabled={accept.isPending} onClick={() => accept.mutate({})}>
            {t("invite.acceptButton")}
          </Button>
        ) : (
          <Alert tone="warning">{t("invite.wrongAccount", { email: invite.email })}</Alert>
        )
      ) : invite.account_exists ? (
        <div className="space-y-3">
          <Alert>{t("invite.loginFirst", { email: invite.email })}</Alert>
          <Link className="text-primary underline" to="/login"
            state={{ from: `/invite/accept?token=${encodeURIComponent(token)}` }}>
            {t("nav.login")}
          </Link>
        </div>
      ) : (
        <form noValidate className="mt-2 space-y-4"
          onSubmit={(e) => void handleSubmit((v) => accept.mutate(v, {
            onError: (err) => applyFieldErrors(err, setError, ["full_name", "password"]),
          }))(e)}>
          <p className="text-sm text-fg-muted">{t("invite.createAccount", { email: invite.email })}</p>
          <TextField label={t("auth.fullName")} autoComplete="name" error={errors.full_name?.message}
            {...register("full_name")} />
          <TextField label={t("auth.password")} type="password" autoComplete="new-password"
            hint={t("auth.passwordHint")} error={errors.password?.message} {...register("password")} />
          <Button type="submit" className="w-full" disabled={accept.isPending}>{t("invite.acceptButton")}</Button>
        </form>
      )}
    </AuthShell>
  );
}
