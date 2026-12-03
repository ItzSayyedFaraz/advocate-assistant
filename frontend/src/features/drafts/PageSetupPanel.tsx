import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { pick } from "../../lib/cases";
import { errorMessage } from "../../lib/errors";
import type { DraftDetail, PageSetup, PresetInfo } from "../../lib/types";

const FONTS = ["Noto Sans Devanagari", "Mukta"];

export function PageSetupPanel({ draft, onClose }: { draft: DraftDetail; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [setup, setSetup] = useState<PageSetup>(draft.page_setup);
  const [preset, setPreset] = useState(draft.preset?.public_id ?? "");
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get<PresetInfo[]>("/presets/") });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["draft", draft.public_id] });
  const save = useMutation({
    mutationFn: () => api.patch<DraftDetail>(`/drafts/${draft.public_id}/`, { page_setup: setup }),
    onSuccess: () => { refresh(); onClose(); },
  });
  const applyPreset = useMutation({
    mutationFn: () => api.patch<DraftDetail>(`/drafts/${draft.public_id}/`, { preset: preset || null, apply_preset: true }),
    onSuccess: (d) => { setSetup(d.page_setup); refresh(); },
  });
  const num = (v: string) => Number(v.replace(",", "."));
  const margin = (side: keyof PageSetup["margins"]) => (
    <TextField label={t(`editor.margin.${side}`)} type="number" min={5} max={60} value={String(setup.margins[side])}
      onChange={(e) => setSetup({ ...setup, margins: { ...setup.margins, [side]: num(e.target.value) } })} />
  );
  const chosen = presets.data?.find((p) => p.public_id === preset);

  return (
    <div className="space-y-4 rounded-md border border-border bg-surface p-4">
      <div className="flex flex-wrap items-end gap-2">
        <SelectField label={t("editor.preset")} value={preset} onChange={(e) => setPreset(e.target.value)}
          options={[{ value: "", label: t("editor.noPreset") }, ...(presets.data ?? []).map((p) => ({
            value: p.public_id, label: `${pick(i18n.resolvedLanguage, p.name_en, p.name_mr)}${p.approval_status === "unverified" ? ` — ${t("library.unverified")}` : ""}`,
          }))]} />
        <Button size="sm" variant="secondary" disabled={applyPreset.isPending} onClick={() => applyPreset.mutate()}>{t("editor.applyPreset")}</Button>
        {chosen?.approval_status === "unverified" ? <Badge tone="warning">{t("library.unverified")}</Badge> : null}
      </div>
      {chosen?.approval_status === "unverified" ? <Alert tone="warning">{t("library.unverifiedPresetNote")}</Alert> : null}
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField label={t("editor.paper")} value={setup.paper} onChange={(e) => setSetup({ ...setup, paper: e.target.value as PageSetup["paper"] })}
          options={[{ value: "A4", label: "A4" }, { value: "Legal", label: t("editor.legalPaper") }]} />
        <SelectField label={t("editor.font")} value={setup.font_family} onChange={(e) => setSetup({ ...setup, font_family: e.target.value })}
          options={FONTS.map((f) => ({ value: f, label: f }))} />
        <TextField label={t("editor.fontSize")} type="number" min={8} max={20} value={String(setup.font_size)}
          onChange={(e) => setSetup({ ...setup, font_size: num(e.target.value) })} />
        <TextField label={t("editor.lineSpacing")} type="number" step="0.1" min={1} max={3} value={String(setup.line_spacing)}
          onChange={(e) => setSetup({ ...setup, line_spacing: num(e.target.value) })} />
        {margin("top")}{margin("bottom")}{margin("left")}{margin("right")}
        <TextField label={t("editor.header")} lang="mr" value={setup.header} onChange={(e) => setSetup({ ...setup, header: e.target.value })} />
        <TextField label={t("editor.footer")} lang="mr" value={setup.footer} onChange={(e) => setSetup({ ...setup, footer: e.target.value })} />
      </div>
      <div className="flex flex-wrap gap-4 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={setup.page_numbers} onChange={(e) => setSetup({ ...setup, page_numbers: e.target.checked })} />{t("editor.pageNumbers")}</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={setup.letterhead} onChange={(e) => setSetup({ ...setup, letterhead: e.target.checked })} />{t("editor.useLetterhead")}</label>
      </div>
      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      {applyPreset.error ? <Alert tone="danger">{errorMessage(t, applyPreset.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button disabled={save.isPending} onClick={() => save.mutate()}>{t("common.save")}</Button>
        <Button variant="ghost" onClick={onClose}>{t("common.cancel")}</Button>
      </div>
    </div>
  );
}
