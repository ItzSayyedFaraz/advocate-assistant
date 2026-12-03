import type { Editor } from "@tiptap/react";
import { useTranslation } from "react-i18next";

import type { Conversion } from "./extension";
import { rememberChoice } from "./transliterate";

/** Other spellings for the word just converted; picking one replaces it and is remembered. */
export function PhoneticBar({ editor, conversion, onChange }: {
  editor: Editor; conversion: Conversion | null; onChange: (c: Conversion | null) => void;
}) {
  const { t } = useTranslation();
  if (!conversion) {
    return <p className="border-b border-border bg-surface px-2 py-1 text-xs text-fg-muted">{t("phonetic.hint")}</p>;
  }
  const current = editor.state.doc.textBetween(conversion.from, conversion.to);
  const pick = (text: string) => {
    const doc = editor.state.doc;
    if (conversion.to > doc.content.size || doc.textBetween(conversion.from, conversion.to) !== current) {
      onChange(null); // the text moved on; nothing to replace
      return;
    }
    editor.chain().focus().insertContentAt({ from: conversion.from, to: conversion.to }, text).run();
    rememberChoice(conversion.latin, text);
    onChange({ ...conversion, to: conversion.from + text.length });
  };
  const choices = [...conversion.options, conversion.latin].filter((o) => o !== current);
  return (
    <div role="group" aria-label={t("phonetic.otherSpellings")} className="flex flex-wrap items-center gap-1 border-b border-border bg-surface px-2 py-1 text-sm">
      <span className="text-xs text-fg-muted">{t("phonetic.typed", { latin: conversion.latin, word: current })}</span>
      {choices.map((o) => (
        <button key={o} type="button" lang={o === conversion.latin ? "en" : "mr"} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(o)}
          className="rounded border border-border px-2 py-0.5 hover:bg-surface-muted">
          {o === conversion.latin ? t("phonetic.keepEnglish", { latin: o }) : o}
        </button>
      ))}
    </div>
  );
}
