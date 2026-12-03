import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Alert, PageHeader } from "../../components/ui/Card";

interface Section { heading: string; body: string }

function InfoPage({ page, draft = false }: { page: "how" | "help" | "privacy" | "terms"; draft?: boolean }) {
  const { t } = useTranslation();
  const sections = t(`info.${page}.sections`, { returnObjects: true }) as Section[];
  return (
    <article className="max-w-3xl space-y-4">
      <PageHeader title={t(`info.${page}.title`)} description={t(`info.${page}.intro`)} />
      {draft ? <Alert tone="warning">{t("info.draftNotice")}</Alert> : null}
      {sections.map((s) => (
        <section key={s.heading} className="space-y-1">
          <h2 className="text-lg font-semibold">{s.heading}</h2>
          <p className="whitespace-pre-line text-sm leading-relaxed">{s.body}</p>
        </section>
      ))}
      <p className="text-xs text-fg-muted">{t("footer.disclaimer")}</p>
      <p className="flex flex-wrap gap-4 text-sm">
        <Link className="text-primary underline" to="/how-it-works">{t("info.how.title")}</Link>
        <Link className="text-primary underline" to="/help">{t("info.help.title")}</Link>
        <Link className="text-primary underline" to="/privacy">{t("info.privacy.title")}</Link>
        <Link className="text-primary underline" to="/terms">{t("info.terms.title")}</Link>
      </p>
    </article>
  );
}

export const HowItWorksPage = () => <InfoPage page="how" />;
export const HelpPage = () => <InfoPage page="help" />;
export const PrivacyPage = () => <InfoPage page="privacy" draft />;
export const TermsPage = () => <InfoPage page="terms" draft />;
