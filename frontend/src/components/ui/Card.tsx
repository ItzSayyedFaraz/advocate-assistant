import type { ReactNode } from "react";

import { cn } from "../../lib/cn";

export function Card({ title, children, className, actions }: {
  title?: string;
  children: ReactNode;
  className?: string;
  actions?: ReactNode;
}) {
  return (
    <section className={cn("rounded-[var(--radius-card)] border border-border bg-surface p-5", className)}>
      {title || actions ? (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {title ? <h2 className="text-lg font-semibold">{title}</h2> : <span />}
          {actions}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function PageHeader({ title, description }: { title: string; description?: string | undefined }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-semibold">{title}</h1>
      {description ? <p className="mt-1 text-fg-muted">{description}</p> : null}
    </div>
  );
}

const tones = {
  info: "border-border bg-surface-muted text-fg",
  success: "border-success/40 bg-success/10 text-success",
  warning: "border-warning/40 bg-warning/10 text-warning",
  danger: "border-danger/40 bg-danger/10 text-danger",
} as const;

export function Alert({ tone = "info", children, role }: {
  tone?: keyof typeof tones;
  children: ReactNode;
  role?: "alert" | "status";
}) {
  return (
    <div role={role ?? (tone === "danger" ? "alert" : "status")}
      className={cn("rounded-md border px-3 py-2 text-sm", tones[tone])}>
      {children}
    </div>
  );
}

export function Badge({ tone = "info", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return <span className={cn("inline-block rounded-full border px-2 py-0.5 text-xs font-semibold", tones[tone])}>{children}</span>;
}
