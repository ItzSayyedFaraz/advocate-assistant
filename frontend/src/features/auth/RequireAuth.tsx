import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation } from "react-router";

import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";

/** Only renders child routes for logged-in users; others go to /login. */
export function RequireAuth() {
  const { t } = useTranslation();
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <LoadingState label={t("common.loading")} />;
  if (me.isError) return <ErrorState message={errorMessage(t, me.error)} onRetry={() => void me.refetch()} retryLabel={t("common.retry")} />;
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

/** Pages like /login redirect away when already logged in. */
export function GuestOnly() {
  const me = useMe();
  if (me.data) return <Navigate to="/app" replace />;
  return <Outlet />;
}
