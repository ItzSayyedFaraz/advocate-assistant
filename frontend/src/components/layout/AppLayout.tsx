import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useNavigate } from "react-router";

import { useUnreadCount } from "../../features/notifications/notifications";
import { AccountClosingView } from "../../features/privacy/PrivacyCards";
import { dismissApprovalNotice, usePendingApprovalNotice } from "../../lib/approvals";
import { hasPermission, isOwner, useLogout, useMe } from "../../lib/auth";
import { cn } from "../../lib/cn";
import { useSiteConfig } from "../../lib/site";
import { Button } from "../ui/Button";
import { Alert } from "../ui/Card";
import { LanguageSwitcher } from "./LanguageSwitcher";

const linkClass = ({ isActive }: { isActive: boolean }) =>
  cn("text-sm whitespace-nowrap", isActive ? "font-semibold text-primary" : "text-fg-muted hover:text-fg");

export function AppLayout() {
  const { t } = useTranslation();
  const me = useMe().data;
  const logout = useLogout();
  const navigate = useNavigate();

  const closing = Boolean(me?.deletion_due_at);
  const chamberClosing = Boolean(me?.membership?.chamber.closing_due_at);
  const active = me?.membership?.status === "active" && !chamberClosing;
  const directory = Boolean(useSiteConfig().data?.public_directory);
  const unread = useUnreadCount(Boolean(me)).data?.unread ?? 0;
  const links: { to: string; label: string; end?: boolean }[] = me && closing
    ? [{ to: "/app", label: t("nav.dashboard"), end: true }]
    : me
    ? [
        { to: "/app", label: t("nav.dashboard"), end: true },
        ...(me.account_type === "client" ? [
          ...(directory ? [{ to: "/find", label: t("nav.findAdvocate") }, { to: "/describe", label: t("nav.describe") }] : []),
          { to: "/app/appointments", label: t("nav.appointments") },
          { to: "/app/messages", label: t("nav.messages") },
        ] : []),
        ...(me.account_type === "advocate" || me.account_type === "junior" ? [
          { to: "/app/appointments", label: t("nav.appointments") },
          { to: "/app/messages", label: t("nav.messages") },
        ] : []),
        ...(["advocate", "junior", "staff", "admin"].includes(me.account_type) ? [{ to: "/app/research", label: t("nav.research") }] : []),
        ...(me.membership && me.account_type !== "client" ? [{ to: "/app/assistant", label: t("nav.assistant") }] : []),
        ...(["advocate", "junior", "moderator", "admin"].includes(me.account_type) ? [{ to: "/app/forum", label: t("nav.forum") }] : []),
        ...(active ? [
          { to: "/app/cases", label: t("nav.cases") },
          { to: "/app/tasks", label: t("nav.tasks") },
          { to: "/app/reviews", label: t("nav.reviews") },
          { to: "/app/calendar", label: t("nav.calendar") },
          { to: "/app/templates", label: t("nav.templates") },
          { to: "/app/downloads", label: t("nav.downloads") },
          { to: "/app/tools", label: t("nav.tools") },
          { to: "/app/dictation", label: t("nav.dictation") },
        ] : []),
        ...(active && hasPermission(me, "clients.view") ? [{ to: "/app/clients", label: t("nav.clients") }] : []),
        ...(me.membership ? [{ to: "/app/team", label: t("nav.team") }] : []),
        ...(me.account_type !== "client" ? [{ to: "/app/chamber", label: t("nav.chamber") }] : []),
        ...(me.can_have_advocate_profile ? [{ to: "/app/advocate-profile", label: t("nav.advocateProfile") }] : []),
        ...(isOwner(me) ? [{ to: "/app/settings", label: t("nav.settings") }, { to: "/app/audit", label: t("nav.audit") }] : []),
        ...(active && me.account_type !== "client" ? [{ to: "/app/subscription", label: t("nav.subscription") }] : []),
        ...(me.account_type === "admin" ? [{ to: "/app/admin", label: t("nav.admin") }] : []),
        { to: "/app/support", label: t("nav.support") },
        { to: "/app/account", label: t("nav.account") },
      ]
    : [
        { to: "/", label: t("nav.home"), end: true },
        ...(directory ? [{ to: "/find", label: t("nav.findAdvocate") }, { to: "/describe", label: t("nav.describe") }] : []),
        { to: "/how-it-works", label: t("nav.howItWorks") },
        { to: "/login", label: t("nav.login") },
        { to: "/signup", label: t("nav.signup") },
      ];

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-10 focus:rounded focus:bg-surface focus:px-3 focus:py-2">
        {t("app.skipToContent")}
      </a>
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <NavLink to={me ? "/app" : "/"} className="min-w-0">
            <p className="text-lg font-semibold leading-tight">{t("app.name")}</p>
            <p className="text-xs text-fg-muted">{t("app.tagline")}</p>
          </NavLink>
          <div className="flex items-center gap-3">
            <LanguageSwitcher />
            {me ? (
              <NavLink to="/app/notifications" className="relative rounded-md border border-border px-3 py-1 text-sm"
                aria-label={t("notifications.bell", { count: unread })}>
                <span aria-hidden="true">🔔</span>
                {unread > 0 ? (
                  <span className="absolute -right-2 -top-2 min-w-5 rounded-full bg-danger px-1 text-center text-xs font-semibold text-primary-fg">{unread}</span>
                ) : null}
              </NavLink>
            ) : null}
            {me ? (
              <Button variant="secondary" size="sm" disabled={logout.isPending}
                onClick={() => logout.mutate(undefined, { onSettled: () => void navigate("/login") })}>
                {t("nav.logout")}
              </Button>
            ) : null}
          </div>
        </div>
        <nav aria-label={t("nav.mainNavigation")} className="mx-auto max-w-6xl overflow-x-auto px-4 pb-3">
          <ul className="flex gap-5">
            {links.map((l) => (
              <li key={l.to}><NavLink to={l.to} end={l.end ?? false} className={linkClass}>{l.label}</NavLink></li>
            ))}
          </ul>
        </nav>
      </header>
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8">
        {chamberClosing && !closing ? <Alert tone="warning">{t("privacy.closing.chamber", { name: me?.membership?.chamber.name ?? "" })}</Alert> : null}
        {me && closing ? <AccountClosingView me={me} /> : (<><ApprovalNotice /><Outlet /></>)}
      </main>
      <footer className="border-t border-border bg-surface">
        <div className="mx-auto max-w-6xl space-y-2 px-4 py-4 text-xs text-fg-muted">
          <p className="flex flex-wrap gap-4">
            <Link className="underline" to="/how-it-works">{t("info.how.title")}</Link>
            <Link className="underline" to="/help">{t("info.help.title")}</Link>
            <Link className="underline" to="/privacy">{t("info.privacy.title")}</Link>
            <Link className="underline" to="/terms">{t("info.terms.title")}</Link>
          </p>
          <p>{t("footer.disclaimer")}</p>
        </div>
      </footer>
    </div>
  );
}

function ApprovalNotice() {
  const { t } = useTranslation();
  const reviewId = usePendingApprovalNotice();
  if (!reviewId) return null;
  return (
    <div role="status" className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-md border border-warning/40 bg-warning/10 px-4 py-3 text-sm">
      <p>{t("approvals.sentNotice")}</p>
      <div className="flex items-center gap-3">
        <Link className="font-semibold text-primary underline" to={`/app/reviews/${reviewId}`} onClick={dismissApprovalNotice}>
          {t("approvals.viewRequest")}
        </Link>
        <Button size="sm" variant="ghost" onClick={dismissApprovalNotice}>{t("common.close")}</Button>
      </div>
    </div>
  );
}
