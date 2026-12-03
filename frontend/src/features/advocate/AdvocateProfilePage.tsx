import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { CheckboxGroup, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState, EmptyState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { formatDate, formatINR } from "../../lib/format";
import { localName, SPOKEN_LANGUAGES, useCourts, usePracticeAreas } from "../../lib/reference";
import type { AdvocateProfile, VerificationRequest, VerificationStatus } from "../../lib/types";

const PROFILE_KEY = ["advocate-profile"] as const;
const VERIFICATION_KEY = ["advocate-profile", "verification"] as const;

const statusTone: Record<VerificationStatus, "info" | "success" | "warning" | "danger"> = {
  unverified: "info", pending: "warning", verified: "success", rejected: "danger",
};

type FormValues = Omit<AdvocateProfile, "full_name" | "years_of_experience" | "verification_status" | "verified_at" | "updated_at" | "enrolment_date" | "consultation_fee" | "listed_at"> & {
  enrolment_date: string;
  consultation_fee: string;
};

const TEXT_FIELDS = ["enrolment_number", "enrolment_date", "state_bar_council", "bar_association", "qualifications",
  "other_courts", "office_address", "city", "district", "state", "pincode", "contact_phone", "contact_email",
  "consultation_fee"] as const;

function toForm(p: AdvocateProfile): FormValues {
  return {
    enrolment_number: p.enrolment_number, enrolment_date: p.enrolment_date ?? "", state_bar_council: p.state_bar_council,
    bar_association: p.bar_association, qualifications: p.qualifications, practice_areas: p.practice_areas,
    courts: p.courts, other_courts: p.other_courts, languages: p.languages, office_address: p.office_address,
    city: p.city, district: p.district, state: p.state, pincode: p.pincode, contact_phone: p.contact_phone,
    contact_email: p.contact_email, consultation_modes: p.consultation_modes, consultation_fee: p.consultation_fee ?? "",
    listed_in_directory: p.listed_in_directory,
  };
}

function ProfileForm({ profile }: { profile: AdvocateProfile }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const areas = usePracticeAreas();
  const courts = useCourts();
  const { register, control, handleSubmit, setError, reset, formState: { errors, isDirty } } = useForm<FormValues>({
    values: toForm(profile),
  });
  const save = useMutation({
    mutationFn: (v: FormValues) =>
      api.patch<AdvocateProfile>("/advocate-profile/", {
        ...v, enrolment_date: v.enrolment_date || null, consultation_fee: v.consultation_fee === "" ? null : v.consultation_fee,
      }),
    onSuccess: (saved) => {
      qc.setQueryData(PROFILE_KEY, saved);
      void qc.invalidateQueries({ queryKey: VERIFICATION_KEY });
      reset(toForm(saved));
    },
  });
  const lang = i18n.resolvedLanguage;
  const err = (name: string) => errors[name as keyof FormValues]?.message as string | undefined;

  return (
    <form noValidate className="space-y-6"
      onSubmit={(e) => void handleSubmit((v) => save.mutate(v, {
        onError: (error) => applyFieldErrors(error, setError, [...TEXT_FIELDS, "practice_areas", "courts", "languages", "consultation_modes"]),
      }))(e)}>
      <Card title={t("advocate.enrolmentSection")}>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label={t("advocate.enrolmentNumber")} error={err("enrolment_number")} {...register("enrolment_number")} />
          <TextField label={t("advocate.enrolmentDate")} type="date" error={err("enrolment_date")} {...register("enrolment_date")}
            hint={profile.years_of_experience !== null
              ? t("advocate.experience", { count: profile.years_of_experience })
              : t("advocate.experienceUnknown")} />
          <TextField label={t("advocate.stateBarCouncil")} error={err("state_bar_council")} {...register("state_bar_council")} />
          <TextField label={t("advocate.barAssociation")} error={err("bar_association")} {...register("bar_association")} />
          <TextField label={t("advocate.qualifications")} className="sm:col-span-2" error={err("qualifications")} {...register("qualifications")} />
        </div>
        <p className="mt-3 text-xs text-fg-muted">{t("advocate.verificationResetNote")}</p>
      </Card>

      <Card title={t("advocate.practiceSection")}>
        <div className="space-y-5">
          {areas.isPending ? <LoadingState label={t("common.loading")} /> : areas.isError ? <ErrorState message={errorMessage(t, areas.error)} /> : (
            <Controller control={control} name="practice_areas" render={({ field }) => (
              <CheckboxGroup legend={t("advocate.practiceAreas")} columns={3} value={field.value} onChange={field.onChange}
                error={err("practice_areas")} options={areas.data.map((a) => ({ value: a.code, label: localName(a, lang) }))} />
            )} />
          )}
          {courts.isPending ? <LoadingState label={t("common.loading")} /> : courts.isError ? <ErrorState message={errorMessage(t, courts.error)} /> : (
            <div className="max-h-72 overflow-y-auto rounded-md border border-border p-3">
              <Controller control={control} name="courts" render={({ field }) => (
                <CheckboxGroup legend={t("advocate.courts")} value={field.value} onChange={field.onChange} error={err("courts")}
                  options={courts.data.map((c) => ({ value: c.code, label: localName(c, lang) }))} />
              )} />
            </div>
          )}
          <TextField label={t("advocate.otherCourts")} error={err("other_courts")} {...register("other_courts")} />
          <Controller control={control} name="languages" render={({ field }) => (
            <CheckboxGroup legend={t("advocate.languages")} columns={3} value={field.value} onChange={field.onChange}
              error={err("languages")} options={SPOKEN_LANGUAGES.map((code) => ({ value: code, label: t(`spokenLanguages.${code}`) }))} />
          )} />
        </div>
      </Card>

      <Card title={t("advocate.officeSection")}>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextAreaField label={t("advocate.officeAddress")} className="sm:col-span-2" error={err("office_address")} {...register("office_address")} />
          <TextField label={t("advocate.city")} error={err("city")} {...register("city")} />
          <TextField label={t("advocate.district")} error={err("district")} {...register("district")} />
          <TextField label={t("advocate.state")} error={err("state")} {...register("state")} />
          <TextField label={t("advocate.pincode")} inputMode="numeric" error={err("pincode")} {...register("pincode")} />
          <TextField label={t("advocate.contactPhone")} type="tel" error={err("contact_phone")} {...register("contact_phone")} />
          <TextField label={t("advocate.contactEmail")} type="email" error={err("contact_email")} {...register("contact_email")} />
        </div>
      </Card>

      <Card title={t("advocate.consultationSection")}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Controller control={control} name="consultation_modes" render={({ field }) => (
            <CheckboxGroup legend={t("advocate.consultationModes")} value={field.value} onChange={field.onChange}
              error={err("consultation_modes")} options={[
                { value: "online", label: t("advocate.modes.online") },
                { value: "in_person", label: t("advocate.modes.in_person") },
              ]} />
          )} />
          <TextField label={t("advocate.consultationFee")} inputMode="decimal" error={err("consultation_fee")}
            hint={profile.consultation_fee ? `${formatINR(Number(profile.consultation_fee))} — ${t("advocate.feeNote")}` : t("advocate.feeNote")}
            {...register("consultation_fee")} />
        </div>
      </Card>

      <Card title={t("advocate.directorySection")}>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" aria-describedby="list-me-hint" {...register("listed_in_directory")} />
          <strong>{t("advocate.listMe")}</strong>
        </label>
        <p id="list-me-hint" className="mt-1 text-sm text-fg-muted">{t("advocate.listMeHint")}</p>
        {err("listed_in_directory") ? <p className="mt-2 text-sm text-danger">{err("listed_in_directory")}</p> : null}
        {profile.listed_in_directory ? <p className="mt-2 text-sm"><Badge tone="success">{t("advocate.listed")}</Badge></p> : null}
      </Card>

      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      {save.isSuccess && !isDirty ? <Alert tone="success">{t("common.saved")}</Alert> : null}
      <Button type="submit" disabled={save.isPending || !isDirty}>{save.isPending ? t("common.saving") : t("common.save")}</Button>
    </form>
  );
}

function VerificationCard({ profile }: { profile: AdvocateProfile }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const history = useQuery({ queryKey: VERIFICATION_KEY, queryFn: () => api.get<VerificationRequest[]>("/advocate-profile/verification/") });
  const upload = useMutation({
    mutationFn: (f: File) => {
      const form = new FormData();
      form.append("file", f);
      return api.upload<VerificationRequest>("/advocate-profile/verification/", form);
    },
    onSuccess: () => {
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      void qc.invalidateQueries({ queryKey: PROFILE_KEY });
      void qc.invalidateQueries({ queryKey: VERIFICATION_KEY });
    },
  });
  const canSubmit = profile.verification_status === "unverified" || profile.verification_status === "rejected";

  return (
    <Card title={t("advocate.verificationTitle")}
      actions={<Badge tone={statusTone[profile.verification_status]}>{t(`verification.${profile.verification_status}`)}</Badge>}>
      <div className="space-y-4">
        <p className="text-fg-muted">{t("advocate.verificationBody")}</p>
        {canSubmit ? (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (file) upload.mutate(file); }}>
            <div>
              <label htmlFor="certificate" className="block text-sm font-semibold">{t("advocate.certificate")}</label>
              <input id="certificate" ref={fileRef} type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                className="mt-1 block text-sm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <p className="mt-1 text-xs text-fg-muted">{t("advocate.certificateHint")}</p>
            </div>
            {upload.error ? <Alert tone="danger">{errorMessage(t, upload.error)}</Alert> : null}
            <Button type="submit" disabled={!file || upload.isPending}>{upload.isPending ? t("common.pleaseWait") : t("advocate.submitVerification")}</Button>
          </form>
        ) : null}
        <div>
          <h3 className="mb-2 font-semibold">{t("advocate.verificationHistory")}</h3>
          {history.isPending ? <LoadingState label={t("common.loading")} /> : history.isError ? (
            <ErrorState message={errorMessage(t, history.error)} onRetry={() => void history.refetch()} retryLabel={t("common.retry")} />
          ) : history.data.length === 0 ? <EmptyState title={t("advocate.noVerificationYet")} /> : (
            <ul className="divide-y divide-border text-sm">
              {history.data.map((vr) => (
                <li key={vr.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>{formatDate(vr.created_at)} · {vr.enrolment_number}</span>
                  <span className="flex items-center gap-3">
                    <Badge>{t(`verification.request.${vr.status}`)}</Badge>
                    <a className="text-primary underline" href={`/api/v1/advocate-profile/verification/${vr.public_id}/certificate/`}>
                      {t("advocate.download")}
                    </a>
                  </span>
                  {vr.reason ? <span className="w-full text-fg-muted">{vr.reason}</span> : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Card>
  );
}

export function AdvocateProfilePage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const profile = useQuery({ queryKey: PROFILE_KEY, queryFn: () => api.get<AdvocateProfile>("/advocate-profile/"), enabled: Boolean(me?.can_have_advocate_profile) });
  if (!me) return null;
  if (!me.can_have_advocate_profile) return <Alert>{t("errors.not_advocate")}</Alert>;
  return (
    <div className="space-y-6">
      <PageHeader title={t("advocate.title")} description={t("advocate.description")} />
      <Alert>{t("advocate.factualNote")}</Alert>
      {profile.isPending ? <LoadingState label={t("common.loading")} /> : profile.isError ? (
        <ErrorState message={errorMessage(t, profile.error)} onRetry={() => void profile.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <>
          <VerificationCard profile={profile.data} />
          <ProfileForm profile={profile.data} />
        </>
      )}
    </div>
  );
}
