import { Extension, type Editor } from "@tiptap/react";
import type { EditorState, Transaction } from "@tiptap/pm/state";
import { Plugin, PluginKey } from "@tiptap/pm/state";

import { loadLearned, suggestions } from "./transliterate";

export interface Conversion {
  from: number;
  to: number;
  latin: string;
  options: string[];
}

interface Options {
  onConvert: (c: Conversion) => void;
}

interface PhoneticStorage {
  enabled: boolean;
}

declare module "@tiptap/core" {
  interface Storage {
    phoneticTyping: PhoneticStorage;
  }
}

/** Switch phonetic typing on or off for one editor. */
export function setPhoneticEnabled(editor: Editor, on: boolean): void {
  editor.storage.phoneticTyping.enabled = on;
}

const BOUNDARY = /^[\s.,;:!?)\]"'।]$/;

/** Replace the English-letter word just before `pos` with its best Devanagari reading. */
export function convertBefore(state: EditorState, pos: number, tr: Transaction): Conversion | null {
  const $pos = state.doc.resolve(pos);
  if (!$pos.parent.isTextblock) return null;
  const before = $pos.parent.textBetween(Math.max(0, $pos.parentOffset - 40), $pos.parentOffset, undefined, "￼");
  const m = /[A-Za-z]+$/.exec(before);
  if (!m) return null;
  const latin = m[0];
  const options = suggestions(latin, loadLearned());
  const best = options[0];
  if (!best) return null;
  const from = pos - latin.length;
  tr.insertText(best, from, pos);
  return { from, to: from + best.length, latin, options };
}

/**
 * Optional phonetic typing: type "nyayalay" and press space → "न्यायालय".
 * Words convert on space, punctuation or Enter; Ctrl+Z brings back the English letters.
 * Works with normal Marathi keyboards too (Devanagari input is left alone).
 * Switch on/off with `editor.storage.phoneticTyping.enabled = true`.
 */
export const PhoneticTyping = Extension.create<Options, PhoneticStorage>({
  name: "phoneticTyping",
  addOptions() {
    return { onConvert: () => undefined };
  },
  addStorage() {
    return { enabled: false };
  },
  addProseMirrorPlugins() {
    const { onConvert } = this.options;
    const storage = this.storage;
    const isEnabled = () => storage.enabled;
    return [
      new Plugin({
        key: new PluginKey("phoneticTyping"),
        props: {
          handleTextInput(view, from, to, text) {
            if (!isEnabled() || !BOUNDARY.test(text) || from !== to) return false;
            const tr = view.state.tr;
            const c = convertBefore(view.state, from, tr);
            if (!c) return false;
            const at = tr.mapping.map(from);
            tr.insertText(text, at, at);
            view.dispatch(tr);
            onConvert(c);
            return true;
          },
          handleKeyDown(view, event) {
            if (!isEnabled() || event.key !== "Enter" || event.isComposing || !view.state.selection.empty) return false;
            const tr = view.state.tr;
            const c = convertBefore(view.state, view.state.selection.from, tr);
            if (c) {
              view.dispatch(tr);
              onConvert(c);
            }
            return false; // let Enter make the new paragraph
          },
        },
      }),
    ];
  },
});
