import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { ErrorState, LoadingState } from "../components/ui/StateViews";
import { useHealth, type CheckValue } from "../lib/health";
import { cn } from "../lib/cn";

const valueTone: Record<CheckValue, string> = {
  ok: "text-success",
  not_applicable: "text-fg-muted",
  missing: "text-warning",
  error: "text-danger",
};

function SystemStatus() {
  const { t } = useTranslation();
  const health = useHealth();

  if (health.isPending) return <LoadingState label={t("status.loading")} />;
  if (health.isError) {
    return <ErrorState message={t("status.error")} onRetry={() => void health.refetch()} retryLabel={t("status.retry")} />;
  }

  const { status, version, checks } = health.data;
  return (
    <div>
      <p className={cn("font-semibold", status === "ok" ? "text-success" : "text-warning")}>
        {status === "ok" ? t("status.overallOk") : t("status.overallDegraded")}
      </p>
      <dl className="mt-3 divide-y divide-border">
        {Object.entries(checks).map(([name, value]) => (
          <div key={name} className="flex justify-between gap-4 py-2 text-sm">
            <dt>{t(`status.check.${name}`, { defaultValue: name })}</dt>
            <dd className={valueTone[value] ?? "text-fg-muted"}>{t(`status.value.${value}`)}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-xs text-fg-muted">{t("status.version", { version })}</p>
    </div>
  );
}

export function HomePage() {
  const { t } = useTranslation();
  return (
    <div className="space-y-6">
      <section>
        <h1 className="text-2xl font-semibold">{t("home.title")}</h1>
        <p className="mt-2 text-fg-muted">{t("home.intro")}</p>
        <p className="mt-4 inline-block rounded-md bg-surface-muted px-3 py-2 text-sm">{t("home.phaseNotice")}</p>
        <p className="mt-4 flex flex-wrap gap-4">
          <Link to="/signup" className="rounded-md bg-primary px-4 py-2 font-semibold text-primary-fg hover:bg-primary-hover">
            {t("home.getStarted")}
          </Link>
          <Link to="/login" className="self-center text-primary underline">{t("nav.login")}</Link>
        </p>
      </section>
      <section
        aria-labelledby="status-heading"
        className="max-w-lg rounded-[var(--radius-card)] border border-border bg-surface p-5"
      >
        <h2 id="status-heading" className="text-lg font-semibold">
          {t("status.title")}
        </h2>
        <SystemStatus />
      </section>
    </div>
  );
}
