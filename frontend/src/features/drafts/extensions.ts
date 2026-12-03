import { Extension, type Editor } from "@tiptap/react";
import { Plugin, PluginKey } from "@tiptap/pm/state";

/** Top-level node types that become one "paragraph" (block) in versions, diffs and review comments. */
const BLOCK_TYPES = ["paragraph", "heading", "bulletList", "orderedList", "blockquote", "table", "horizontalRule", "codeBlock"];

function newBlockId(): string {
  const bytes = new Uint8Array(6);
  crypto.getRandomValues(bytes);
  return `b${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
}

/**
 * Gives every top-level block a stable `blockId` (kept across edits, saves and merges).
 * New or split blocks get a fresh id, so ids are always unique within the document.
 */
export const BlockId = Extension.create({
  name: "blockId",
  addGlobalAttributes() {
    return [{
      types: BLOCK_TYPES,
      attributes: {
        blockId: {
          default: null,
          parseHTML: (el: HTMLElement) => el.getAttribute("data-block-id"),
          renderHTML: (attrs: Record<string, unknown>) => (attrs.blockId ? { "data-block-id": String(attrs.blockId) } : {}),
        },
      },
    }];
  },
  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: new PluginKey("blockId"),
        appendTransaction: (transactions, _old, state) => {
          if (!transactions.some((tr) => tr.docChanged)) return null;
          const seen = new Set<string>();
          let tr = state.tr;
          let changed = false;
          state.doc.forEach((node, offset) => {
            const id = node.attrs.blockId as string | null | undefined;
            if (!BLOCK_TYPES.includes(node.type.name)) return;
            if (!id || seen.has(id)) {
              const fresh = newBlockId();
              tr = tr.setNodeMarkup(offset, undefined, { ...node.attrs, blockId: fresh });
              seen.add(fresh);
              changed = true;
            } else {
              seen.add(id);
            }
          });
          return changed ? tr.setMeta("addToHistory", false) : null;
        },
      }),
    ];
  },
});

export interface Match { from: number; to: number }

/** All matches of `query` inside text nodes (case-insensitive for Latin; exact for Devanagari). */
export function findMatches(editor: Editor, query: string): Match[] {
  const out: Match[] = [];
  if (!query) return out;
  const needle = query.toLocaleLowerCase();
  editor.state.doc.descendants((node, pos) => {
    if (!node.isText || !node.text) return;
    const hay = node.text.toLocaleLowerCase();
    let i = hay.indexOf(needle);
    while (i !== -1) {
      out.push({ from: pos + i, to: pos + i + query.length });
      i = hay.indexOf(needle, i + Math.max(needle.length, 1));
    }
  });
  return out;
}

export function replaceAll(editor: Editor, query: string, replacement: string): number {
  const matches = findMatches(editor, query);
  if (!matches.length) return 0;
  const tr = editor.state.tr;
  for (const m of [...matches].reverse()) {
    if (replacement) tr.insertText(replacement, m.from, m.to);
    else tr.delete(m.from, m.to);
  }
  editor.view.dispatch(tr);
  return matches.length;
}
