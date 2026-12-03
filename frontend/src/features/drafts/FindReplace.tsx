import type { Editor } from "@tiptap/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { findMatches, replaceAll } from "./extensions";

export function FindReplace({ editor, onClose }: { editor: Editor; onClose: () => void }) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [replacement, setReplacement] = useState("");
  const [index, setIndex] = useState(-1);
  const [message, setMessage] = useState("");
  const matches = findMatches(editor, query);

  const goTo = (i: number) => {
    const m = matches[i];
    if (!m) return;
    setIndex(i);
    editor.chain().focus().setTextSelection(m).scrollIntoView().run();
  };
  const next = () => {
    if (!matches.length) { setMessage(t("editor.noMatches")); return; }
    setMessage("");
    goTo((index + 1) % matches.length);
  };
  const replaceOne = () => {
    const sel = editor.state.selection;
    const current = matches.find((m) => m.from === sel.from && m.to === sel.to);
    if (!current) { next(); return; }
    editor.chain().focus().insertContentAt(current, replacement).run();
    setIndex(index - 1);
  };
  const all = () => {
    const n = replaceAll(editor, query, replacement);
    setIndex(-1);
    setMessage(t("editor.replacedCount", { count: n }));
  };

  return (
    <div role="search" aria-label={t("editor.findReplace")} className="flex flex-wrap items-end gap-2 border-b border-border bg-surface-muted p-2 text-sm">
      <label className="grid gap-1">
        <span>{t("editor.find")}</span>
        <input lang="mr" className="h-8 rounded border border-border bg-surface px-2" value={query}
          onChange={(e) => { setQuery(e.target.value); setIndex(-1); setMessage(""); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); next(); } }} />
      </label>
      <label className="grid gap-1">
        <span>{t("editor.replaceWith")}</span>
        <input lang="mr" className="h-8 rounded border border-border bg-surface px-2" value={replacement} onChange={(e) => setReplacement(e.target.value)} />
      </label>
      <Button size="sm" variant="secondary" disabled={!query} onClick={next}>{t("editor.findNext")}</Button>
      <Button size="sm" variant="secondary" disabled={!query} onClick={replaceOne}>{t("editor.replace")}</Button>
      <Button size="sm" variant="secondary" disabled={!query} onClick={all}>{t("editor.replaceAll")}</Button>
      <span aria-live="polite" className="text-fg-muted">
        {message || (query ? t("editor.matchCount", { count: matches.length }) : "")}
      </span>
      <Button size="sm" variant="ghost" onClick={onClose}>{t("common.close")}</Button>
    </div>
  );
}
