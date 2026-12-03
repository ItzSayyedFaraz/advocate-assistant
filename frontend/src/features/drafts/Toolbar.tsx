import { useEditorState, type Editor } from "@tiptap/react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "../../lib/cn";

function Tool({ label, active, disabled, onClick, children }: {
  label: string; active?: boolean; disabled?: boolean; onClick: () => void; children: ReactNode;
}) {
  return (
    <button type="button" aria-label={label} title={label} aria-pressed={active ?? undefined} disabled={disabled}
      onMouseDown={(e) => e.preventDefault()} onClick={onClick}
      className={cn("h-8 min-w-8 rounded px-2 text-sm hover:bg-surface-muted disabled:opacity-40", active && "bg-primary/15 font-semibold text-primary")}>
      {children}
    </button>
  );
}

const Sep = () => <span aria-hidden="true" className="mx-1 h-6 w-px bg-border" />;

export function Toolbar({ editor }: { editor: Editor }) {
  const { t } = useTranslation();
  const s = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: e.isActive("bold"), italic: e.isActive("italic"), underline: e.isActive("underline"), strike: e.isActive("strike"),
      h1: e.isActive("heading", { level: 1 }), h2: e.isActive("heading", { level: 2 }), h3: e.isActive("heading", { level: 3 }),
      bullet: e.isActive("bulletList"), ordered: e.isActive("orderedList"), quote: e.isActive("blockquote"),
      left: e.isActive({ textAlign: "left" }), center: e.isActive({ textAlign: "center" }),
      right: e.isActive({ textAlign: "right" }), justify: e.isActive({ textAlign: "justify" }),
      inTable: e.isActive("table"), canUndo: e.can().undo(), canRedo: e.can().redo(),
    }),
  });
  const c = () => editor.chain().focus();
  return (
    <div role="toolbar" aria-label={t("editor.toolbar")} className="flex flex-wrap items-center gap-0.5 border-b border-border bg-surface p-1">
      <Tool label={t("editor.undo")} disabled={!s.canUndo} onClick={() => c().undo().run()}>↶</Tool>
      <Tool label={t("editor.redo")} disabled={!s.canRedo} onClick={() => c().redo().run()}>↷</Tool>
      <Sep />
      <Tool label={t("editor.bold")} active={s.bold} onClick={() => c().toggleBold().run()}><b>B</b></Tool>
      <Tool label={t("editor.italic")} active={s.italic} onClick={() => c().toggleItalic().run()}><i>I</i></Tool>
      <Tool label={t("editor.underline")} active={s.underline} onClick={() => c().toggleUnderline().run()}><u>U</u></Tool>
      <Tool label={t("editor.strike")} active={s.strike} onClick={() => c().toggleStrike().run()}><s>S</s></Tool>
      <Sep />
      <Tool label={t("editor.h1")} active={s.h1} onClick={() => c().toggleHeading({ level: 1 }).run()}>H1</Tool>
      <Tool label={t("editor.h2")} active={s.h2} onClick={() => c().toggleHeading({ level: 2 }).run()}>H2</Tool>
      <Tool label={t("editor.h3")} active={s.h3} onClick={() => c().toggleHeading({ level: 3 }).run()}>H3</Tool>
      <Tool label={t("editor.bulletList")} active={s.bullet} onClick={() => c().toggleBulletList().run()}>•</Tool>
      <Tool label={t("editor.numberedList")} active={s.ordered} onClick={() => c().toggleOrderedList().run()}>1.</Tool>
      <Tool label={t("editor.quote")} active={s.quote} onClick={() => c().toggleBlockquote().run()}>❝</Tool>
      <Sep />
      <Tool label={t("editor.alignLeft")} active={s.left} onClick={() => c().setTextAlign("left").run()}>⇤</Tool>
      <Tool label={t("editor.alignCenter")} active={s.center} onClick={() => c().setTextAlign("center").run()}>↔</Tool>
      <Tool label={t("editor.alignRight")} active={s.right} onClick={() => c().setTextAlign("right").run()}>⇥</Tool>
      <Tool label={t("editor.justify")} active={s.justify} onClick={() => c().setTextAlign("justify").run()}>≡</Tool>
      <Sep />
      <Tool label={t("editor.insertTable")} onClick={() => c().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()}>▦</Tool>
      {s.inTable ? (
        <>
          <Tool label={t("editor.addRow")} onClick={() => c().addRowAfter().run()}>+R</Tool>
          <Tool label={t("editor.addColumn")} onClick={() => c().addColumnAfter().run()}>+C</Tool>
          <Tool label={t("editor.deleteRow")} onClick={() => c().deleteRow().run()}>−R</Tool>
          <Tool label={t("editor.deleteColumn")} onClick={() => c().deleteColumn().run()}>−C</Tool>
          <Tool label={t("editor.deleteTable")} onClick={() => c().deleteTable().run()}>✕▦</Tool>
        </>
      ) : null}
      <Tool label={t("editor.horizontalRule")} onClick={() => c().setHorizontalRule().run()}>―</Tool>
    </div>
  );
}
