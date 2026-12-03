import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { cn } from "../../lib/cn";
import type { Block, DiffRow, Segment } from "../../lib/types";
import { newBlockId } from "./blocks";

/** Paragraph editor: each paragraph keeps a stable id so comments and diffs follow it. */
export function BlockEditor({ blocks, onChange }: { blocks: Block[]; onChange: (next: Block[]) => void }) {
  const { t } = useTranslation();
  const update = (i: number, text: string) => onChange(blocks.map((b, j) => (j === i ? { ...b, text } : b)));
  const insert = (i: number) => onChange([...blocks.slice(0, i + 1), { id: newBlockId(), text: "" }, ...blocks.slice(i + 1)]);
  const remove = (i: number) => onChange(blocks.filter((_, j) => j !== i));
  const swap = (i: number, j: number) => {
    const next = [...blocks];
    const a = next[i];
    const b = next[j];
    if (!a || !b) return;
    next[i] = b;
    next[j] = a;
    onChange(next);
  };
  return (
    <div className="space-y-3">
      {blocks.map((b, i) => (
        <div key={b.id} className="rounded-md border border-border p-2">
          <label className="block text-xs font-semibold text-fg-muted" htmlFor={`blk-${b.id}`}>{t("documents.paragraph", { n: i + 1 })}</label>
          <textarea id={`blk-${b.id}`} lang="mr" className="mt-1 min-h-20 w-full rounded border border-border bg-surface p-2 text-base"
            value={b.text} onChange={(e) => update(i, e.target.value)} />
          <div className="mt-1 flex flex-wrap gap-1">
            <Button size="sm" variant="ghost" onClick={() => insert(i)}>{t("documents.addBelow")}</Button>
            <Button size="sm" variant="ghost" disabled={i === 0} onClick={() => swap(i, i - 1)}>{t("documents.moveUp")}</Button>
            <Button size="sm" variant="ghost" disabled={i === blocks.length - 1} onClick={() => swap(i, i + 1)}>{t("documents.moveDown")}</Button>
            <Button size="sm" variant="ghost" onClick={() => remove(i)}>{t("documents.removeParagraph")}</Button>
          </div>
        </div>
      ))}
      <Button size="sm" variant="secondary" onClick={() => onChange([...blocks, { id: newBlockId(), text: "" }])}>{t("documents.addParagraph")}</Button>
    </div>
  );
}

export function ReadView({ blocks }: { blocks: Block[] }) {
  const { t } = useTranslation();
  if (!blocks.length) return <p className="text-sm text-fg-muted">{t("documents.emptyDoc")}</p>;
  return <div className="space-y-3">{blocks.map((b) => <p key={b.id} lang="mr" className="whitespace-pre-wrap">{b.text}</p>)}</div>;
}

function Segs({ segs }: { segs: Segment[] }) {
  return (
    <>
      {segs.map((s, i) =>
        s.op === "equal" ? <span key={i}>{s.text}</span>
          : s.op === "insert" ? <ins key={i} className="bg-success/20 no-underline">{s.text}</ins>
            : <del key={i} className="bg-danger/20">{s.text}</del>)}
    </>
  );
}

/** Side-by-side comparison. Words are compared whole, so Marathi letters are never split. */
export function DiffView({ rows, comments = {}, onComment }: {
  rows: DiffRow[];
  comments?: Record<string, { body: string; author_name: string }[]>;
  onComment?: (blockId: string) => void;
}) {
  const { t } = useTranslation();
  if (!rows.length) return <p className="text-sm text-fg-muted">{t("documents.noChanges")}</p>;
  return (
    <div className="space-y-2">
      <div className="hidden grid-cols-2 gap-2 text-xs font-semibold text-fg-muted md:grid">
        <span>{t("documents.before")}</span><span>{t("documents.after")}</span>
      </div>
      {rows.map((r) => (
        <div key={r.block_id} className={cn("rounded-md border p-2", r.status === "same" ? "border-border" : "border-warning/50")}>
          <div className="grid gap-2 md:grid-cols-2">
            <p lang="mr" className="whitespace-pre-wrap text-sm"><span className="sr-only">{t("documents.before")}: </span><Segs segs={r.left} /></p>
            <p lang="mr" className="whitespace-pre-wrap text-sm"><span className="sr-only">{t("documents.after")}: </span><Segs segs={r.right} /></p>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            <span>{t(`documents.rowStatus.${r.status}`)}</span>
            {onComment ? <Button size="sm" variant="ghost" onClick={() => onComment(r.block_id)}>{t("reviews.commentHere")}</Button> : null}
          </div>
          {(comments[r.block_id] ?? []).map((c, i) => (
            <p key={i} className="mt-1 rounded bg-surface-muted p-2 text-sm">💬 {c.body} <span className="text-xs text-fg-muted">— {c.author_name}</span></p>
          ))}
        </div>
      ))}
    </div>
  );
}
