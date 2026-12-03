import { useTranslation } from "react-i18next";

export function RouteErrorPage() {
  const { t } = useTranslation();
  return (
    <div role="alert" className="mx-auto max-w-xl space-y-3 px-4 py-16">
      <h1 className="text-2xl font-semibold">{t("routeError.title")}</h1>
      <p className="text-fg-muted">{t("routeError.body")}</p>
    </div>
  );
}
