import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { Alert } from "../../components/ui/Card";
import { LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { AuthShell } from "./AuthShell";

export function VerifyEmailPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const verify = useMutation({ mutationFn: () => api.post("/auth/verify-email/", { token }) });
  const started = useRef(false);

  useEffect(() => {
    if (token && !started.current) {
      started.current = true;
      verify.mutate();
    }
  }, [token, verify]);

  return (
    <AuthShell title={t("auth.verifyTitle")}>
      {!token ? <Alert tone="danger">{t("errors.invalid_token")}</Alert> : null}
      {verify.isPending ? <LoadingState label={t("auth.verifying")} /> : null}
      {verify.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">{t("auth.verified")}</Alert>
          <Link className="text-primary underline" to="/login">{t("auth.goToLogin")}</Link>
        </div>
      ) : null}
      {verify.error ? (
        <div className="space-y-4">
          <Alert tone="danger">{errorMessage(t, verify.error)}</Alert>
          <Link className="text-primary underline" to="/check-email">{t("auth.resendLink")}</Link>
        </div>
      ) : null}
    </AuthShell>
  );
}
