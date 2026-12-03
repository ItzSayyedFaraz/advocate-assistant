import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { AuthShell } from "./AuthShell";

export function CheckEmailPage() {
  const { t } = useTranslation();
  const location = useLocation();
  const [email, setEmail] = useState((location.state as { email?: string } | null)?.email ?? "");
  const resend = useMutation({ mutationFn: () => api.post("/auth/resend-verification/", { email }) });

  return (
    <AuthShell title={t("auth.checkEmailTitle")}
      footer={<Link className="text-primary underline" to="/login">{t("auth.goToLogin")}</Link>}>
      <p className="mb-4 text-fg-muted">{t("auth.checkEmailBody")}</p>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); resend.mutate(); }}>
        <TextField label={t("auth.email")} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <Button type="submit" variant="secondary" disabled={resend.isPending || !email}>{t("auth.resendButton")}</Button>
        {resend.isSuccess ? <Alert tone="success">{t("auth.emailSentGeneric")}</Alert> : null}
        {resend.error ? <Alert tone="danger">{errorMessage(t, resend.error)}</Alert> : null}
      </form>
    </AuthShell>
  );
}
