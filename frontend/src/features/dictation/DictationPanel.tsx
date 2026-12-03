import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { SelectField, TextAreaField } from "../../components/ui/Field";
import { DICTATION_LANGS, PARAGRAPH, appendChunk, createSpeechEngine, type DictationLang } from "./speech";

/**
 * Press the mic, speak, see the text appear live; edit it; then insert it into a draft (or the
 * caller's own action). Spoken commands: "new paragraph" / "full stop" (and Marathi/Hindi).
 */
export function DictationPanel({ defaultLang = "mr-IN", onInsert, insertLabel, onClose, children }: {
  defaultLang?: DictationLang;
  onInsert?: (text: string) => void;
  insertLabel?: string;
  onClose?: () => void;
  children?: (text: string, reset: () => void) => ReactNode;
}) {
  const { t } = useTranslation();
  const engine = useMemo(() => createSpeechEngine(), []);
  const [lang, setLang] = useState<DictationLang>(defaultLang);
  const [text, setText] = useState("");
  const [interim, setInterim] = useState("");
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => () => engine?.stop(), [engine]);

  const start = () => {
    if (!engine) return;
    setError("");
    setListening(true);
    engine.start(lang, {
      onInterim: setInterim,
      onFinal: (chunk) => setText((prev) => appendChunk(prev, chunk, lang)),
      onError: (code) => { setError(code); setListening(false); },
      onEnd: () => setListening(false),
    });
  };
  const stop = () => { engine?.stop(); setListening(false); };
  const add = (symbol: string) => setText((prev) => (symbol === PARAGRAPH ? `${prev.trimEnd()}${PARAGRAPH}` : `${prev.trimEnd()}${symbol}`));
  const reset = () => { setText(""); setInterim(""); };
  const stopSign = lang === "hi-IN" ? "।" : ".";

  return (
    <section aria-label={t("dictation.title")} className="space-y-3 rounded-md border border-border bg-surface p-3">
      {!engine ? <Alert tone="warning">{t("dictation.unsupported")}</Alert> : null}
      <div className="flex flex-wrap items-end gap-2">
        <SelectField label={t("dictation.language")} value={lang} disabled={listening} onChange={(e) => setLang(e.target.value as DictationLang)}
          options={DICTATION_LANGS.map((l) => ({ value: l, label: t(`dictation.langs.${l}`) }))} />
        {listening ? (
          <Button variant="danger" onClick={stop} aria-pressed="true">{t("dictation.stop")}</Button>
        ) : (
          <Button onClick={start} disabled={!engine} aria-pressed="false">🎤 {t("dictation.start")}</Button>
        )}
        <Button size="sm" variant="secondary" onClick={() => add(PARAGRAPH)}>{t("dictation.newParagraph")}</Button>
        <Button size="sm" variant="secondary" onClick={() => add(stopSign)}>{t("dictation.fullStop")}</Button>
        <Button size="sm" variant="ghost" disabled={!text} onClick={reset}>{t("dictation.clear")}</Button>
        {onClose ? <Button size="sm" variant="ghost" onClick={() => { stop(); onClose(); }}>{t("common.close")}</Button> : null}
      </div>
      <div role="status" aria-live="polite">
        {listening ? (
          <p className="flex items-center gap-2 text-sm font-semibold text-danger">
            <span aria-hidden="true" className="inline-block h-3 w-3 animate-pulse rounded-full bg-danger" />
            {t("dictation.recording")}
          </p>
        ) : null}
      </div>
      {error ? <Alert tone="danger">{t(`dictation.errors.${error}`, { defaultValue: t("dictation.errors.other") })}</Alert> : null}
      <TextAreaField label={t("dictation.text")} lang={lang.slice(0, 2)} rows={8} value={text} onChange={(e) => setText(e.target.value)} />
      {interim ? <p className="text-sm italic text-fg-muted" lang={lang.slice(0, 2)} aria-hidden="true">{interim}</p> : null}
      <p className="text-xs text-fg-muted">{t("dictation.commandsHint")}</p>
      <p className="text-xs text-fg-muted">{t("dictation.privacy")}</p>
      <div className="flex flex-wrap gap-2">
        {onInsert ? <Button disabled={!text.trim()} onClick={() => { stop(); onInsert(text); reset(); }}>{insertLabel ?? t("dictation.insert")}</Button> : null}
        {children?.(text, reset)}
      </div>
    </section>
  );
}
