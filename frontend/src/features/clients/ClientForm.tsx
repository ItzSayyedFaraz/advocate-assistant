import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import type { ClientRecord } from "../../lib/types";

const FIELDS = ["name", "phone", "whatsapp_phone", "email", "address", "city", "preferred_language", "notes"] as const;

export type ClientValues = Pick<ClientRecord, (typeof FIELDS)[number]>;

export function ClientForm({ initial, submitLabel, pending, error, onSubmit, onCancel }: {
  initial?: Partial<ClientValues>;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onSubmit: (values: ClientValues, setError: Parameters<typeof applyFieldErrors<ClientValues>>[1]) => void;
  onCancel?: () => void;
}) {
  const { t } = useTranslation();
  const phone = z.string().regex(/^(\+?[0-9 -]{7,20})?$/, t("validation.phone"));
  const schema = z.object({
    name: z.string().trim().min(2, t("validation.nameMin")),
    phone, whatsapp_phone: phone,
    email: z.union([z.literal(""), z.email(t("validation.email"))]),
    address: z.string(), city: z.string(), notes: z.string(),
    preferred_language: z.enum(["en", "mr"]),
  });
  const { register, handleSubmit, setError, formState: { errors } } = useForm<ClientValues>({
    resolver: zodResolver(schema),
    values: { name: "", phone: "", whatsapp_phone: "", email: "", address: "", city: "", preferred_language: "mr", notes: "", ...initial },
  });
  return (
    <form noValidate className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => void handleSubmit((v) => onSubmit(v, setError))(e)}>
      <TextField label={t("clients.name")} className="sm:col-span-2" error={errors.name?.message} {...register("name")} />
      <TextField label={t("clients.phone")} type="tel" error={errors.phone?.message} {...register("phone")} />
      <TextField label={t("clients.whatsapp")} type="tel" hint={t("clients.whatsappHint")} error={errors.whatsapp_phone?.message} {...register("whatsapp_phone")} />
      <TextField label={t("clients.email")} type="email" error={errors.email?.message} {...register("email")} />
      <TextField label={t("clients.city")} {...register("city")} />
      <SelectField label={t("clients.language")} options={[{ value: "mr", label: "मराठी" }, { value: "en", label: "English" }]} {...register("preferred_language")} />
      <TextAreaField label={t("clients.address")} className="sm:col-span-2" {...register("address")} />
      <TextAreaField label={t("clients.notes")} className="sm:col-span-2" {...register("notes")} />
      {error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, error)}</Alert></div> : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={pending}>{pending ? t("common.saving") : submitLabel}</Button>
        {onCancel ? <Button variant="ghost" onClick={onCancel}>{t("common.cancel")}</Button> : null}
      </div>
    </form>
  );
}

export const CLIENT_FIELDS = FIELDS;
