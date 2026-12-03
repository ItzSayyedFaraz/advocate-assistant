import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { isOwner, useMe } from "../../lib/auth";

/** Signed-in home. Only shows real account state; the full dashboard arrives in Phase 2. */
export function AppHomePage() {
  const { t } = useTranslation();
  const me = useMe().data;
  if (!me) return null;
  const membership = me.membership;
  const steps: { to: string; label: string }[] = [];
  if (me.can_have_advocate_profile) steps.push({ to: "/app/advocate-profile", label: t("home.stepProfile") });
  if (me.account_type === "advocate" && !membership) steps.push({ to: "/app/chamber", label: t("home.stepChamber") });
  if (isOwner(me)) steps.push({ to: "/app/team", label: t("home.stepTeam") });
  if (!me.totp_enabled && me.account_type !== "client") steps.push({ to: "/app/account", label: t("home.stepTwoFactor") });

  return (
    <div className="space-y-6">
      <PageHeader title={t("home.welcomeUser", { name: me.full_name })} />
      {membership?.status === "suspended" ? <Alert tone="warning">{t("errors.membership_suspended")}</Alert> : null}
      <Card title={t("home.yourAccount")}>
        <dl className="grid gap-3 sm:grid-cols-2">
          <div><dt className="text-sm text-fg-muted">{t("home.accountType")}</dt><dd>{t(`accountTypes.${me.account_type}`)}</dd></div>
          <div><dt className="text-sm text-fg-muted">{t("auth.email")}</dt><dd className="break-all">{me.email}</dd></div>
          <div>
            <dt className="text-sm text-fg-muted">{t("home.chamber")}</dt>
            <dd>{membership ? <>{membership.chamber.name} <Badge>{t(`roles.${membership.role}`)}</Badge></> : t("home.noChamber")}</dd>
          </div>
          <div>
            <dt className="text-sm text-fg-muted">{t("account.twoFactorTitle")}</dt>
            <dd>{me.totp_enabled ? <Badge tone="success">{t("account.twoFactorOn")}</Badge> : <Badge>{t("account.twoFactorOff")}</Badge>}</dd>
          </div>
        </dl>
      </Card>
      {steps.length ? (
        <Card title={t("home.nextSteps")}>
          <ul className="list-disc space-y-1 pl-5">
            {steps.map((s) => <li key={s.to}><Link className="text-primary underline" to={s.to}>{s.label}</Link></li>)}
          </ul>
        </Card>
      ) : null}
      {me.account_type === "client" ? <Alert>{t("home.clientNote")}</Alert> : null}
      {me.account_type === "junior" && !membership ? <Alert>{t("home.juniorNoChamber")}</Alert> : null}
    </div>
  );
}
