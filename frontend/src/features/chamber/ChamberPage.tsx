import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { isOwner, ME_KEY, useMe } from "../../lib/auth";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { Chamber } from "../../lib/types";

const CHAMBER_KEY = ["chamber"] as const;
const FIELDS = ["name", "address", "city", "phone", "email"] as const;

function useChamberSchema() {
  const { t } = useTranslation();
  return z.object({
    name: z.string().trim().min(2, t("validation.nameMin")),
    address: z.string(),
    city: z.string(),
    phone: z.string(),
    email: z.union([z.literal(""), z.email(t("validation.email"))]),
  });
}
type ChamberValues = z.infer<ReturnType<typeof useChamberSchema>>;

function ChamberForm({ initial, readOnly, onSubmit, pending, submitLabel, error, saved }: {
  initial: ChamberValues;
  readOnly: boolean;
  onSubmit: (v: ChamberValues, setError: Parameters<typeof applyFieldErrors<ChamberValues>>[1]) => void;
  pending: boolean;
  submitLabel: string;
  error: unknown;
  saved: boolean;
}) {
  const { t } = useTranslation();
  const schema = useChamberSchema();
  const { register, handleSubmit, setError, formState: { errors, isDirty } } = useForm<ChamberValues>({
    resolver: zodResolver(schema),
    values: initial,
  });
  return (
    <form noValidate className="grid max-w-2xl gap-4 sm:grid-cols-2" onSubmit={(e) => void handleSubmit((v) => onSubmit(v, setError))(e)}>
      <TextField label={t("chamber.name")} className="sm:col-span-2" disabled={readOnly} error={errors.name?.message} {...register("name")} />
      <TextAreaField label={t("chamber.address")} className="sm:col-span-2" disabled={readOnly} {...register("address")} />
      <TextField label={t("chamber.city")} disabled={readOnly} {...register("city")} />
      <TextField label={t("chamber.phone")} type="tel" disabled={readOnly} {...register("phone")} />
      <TextField label={t("chamber.email")} type="email" disabled={readOnly} error={errors.email?.message} {...register("email")} />
      {error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, error)}</Alert></div> : null}
      {saved && !isDirty ? <div className="sm:col-span-2"><Alert tone="success">{t("common.saved")}</Alert></div> : null}
      {!readOnly ? (
        <div className="sm:col-span-2">
          <Button type="submit" disabled={pending || (!isDirty && submitLabel === t("common.save"))}>{submitLabel}</Button>
        </div>
      ) : null}
    </form>
  );
}

function CreateChamber() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: (v: ChamberValues) => api.post<Chamber>("/chambers/", v),
    onSuccess: (chamber) => {
      qc.setQueryData(CHAMBER_KEY, chamber);
      void qc.invalidateQueries({ queryKey: ME_KEY });
    },
  });
  return (
    <Card title={t("chamber.createTitle")}>
      <p className="mb-4 text-fg-muted">{t("chamber.createBody")}</p>
      <ChamberForm initial={{ name: "", address: "", city: "", phone: "", email: "" }} readOnly={false}
        pending={create.isPending} submitLabel={t("chamber.createButton")} error={create.error} saved={false}
        onSubmit={(v, setError) => create.mutate(v, { onError: (err) => applyFieldErrors(err, setError, FIELDS) })} />
    </Card>
  );
}

export function ChamberPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const me = useMe().data;
  const hasChamber = Boolean(me?.membership);
  const chamber = useQuery({ queryKey: CHAMBER_KEY, queryFn: () => api.get<Chamber>("/chambers/current/"), enabled: hasChamber && me?.membership?.status === "active" });
  const update = useMutation({
    mutationFn: (v: ChamberValues) => api.patch<Chamber>("/chambers/current/", v),
    onSuccess: (c) => {
      qc.setQueryData(CHAMBER_KEY, c);
      void qc.invalidateQueries({ queryKey: ME_KEY });
    },
  });
  if (!me) return null;

  if (!hasChamber) {
    return (
      <div className="space-y-6">
        <PageHeader title={t("chamber.title")} />
        {me.account_type === "advocate" ? <CreateChamber /> : <Alert>{t("chamber.advocateOnly")}</Alert>}
      </div>
    );
  }
  if (me.membership?.status !== "active") return <Alert tone="warning">{t("errors.membership_suspended")}</Alert>;

  const owner = isOwner(me);
  return (
    <div className="space-y-6">
      <PageHeader title={t("chamber.title")} />
      {chamber.isPending ? <LoadingState label={t("common.loading")} /> : chamber.isError ? (
        <ErrorState message={errorMessage(t, chamber.error)} onRetry={() => void chamber.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <Card title={chamber.data.name}>
          <p className="mb-4 text-sm text-fg-muted">
            {t("chamber.ownerLine", { name: chamber.data.owner_name, date: formatDate(chamber.data.created_at) })}
          </p>
          {!owner ? <div className="mb-4"><Alert>{t("chamber.onlyOwnerEdits")}</Alert></div> : null}
          <ChamberForm readOnly={!owner} pending={update.isPending} submitLabel={t("common.save")} error={update.error}
            saved={update.isSuccess}
            initial={{ name: chamber.data.name, address: chamber.data.address, city: chamber.data.city, phone: chamber.data.phone, email: chamber.data.email }}
            onSubmit={(v, setError) => update.mutate(v, { onError: (err) => applyFieldErrors(err, setError, FIELDS) })} />
        </Card>
      )}
    </div>
  );
}
