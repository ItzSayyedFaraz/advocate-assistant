/**
 * Dictation (speech → text) behind a small adapter, so the free browser engine can later be
 * swapped for a server engine (e.g. an Indic speech model) without touching the screens.
 *
 * Browser engine: the Web Speech API (Chrome / Edge) with mr-IN, hi-IN, en-IN. The app never
 * records or stores audio; the browser's own speech service turns speech into text (D-081).
 */

export type DictationLang = "mr-IN" | "hi-IN" | "en-IN";
export const DICTATION_LANGS: DictationLang[] = ["mr-IN", "hi-IN", "en-IN"];

export interface SpeechHandlers {
  onInterim: (text: string) => void;
  onFinal: (text: string) => void;
  onError: (code: string) => void;
  onEnd: () => void;
}

export interface SpeechEngine {
  readonly name: string;
  start: (lang: DictationLang, handlers: SpeechHandlers) => void;
  stop: () => void;
}

interface RecognitionResult { isFinal: boolean; 0: { transcript: string } }
interface RecognitionEvent { resultIndex: number; results: ArrayLike<RecognitionResult> }
interface Recognition {
  lang: string; continuous: boolean; interimResults: boolean;
  onresult: ((e: RecognitionEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void; abort: () => void;
}
type RecognitionCtor = new () => Recognition;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/** Browser engine. Chrome ends a session after a pause, so we restart until the user stops. */
class BrowserSpeechEngine implements SpeechEngine {
  readonly name = "browser";
  private rec: Recognition | null = null;
  private wanted = false;

  constructor(private readonly Ctor: RecognitionCtor) {}

  start(lang: DictationLang, h: SpeechHandlers): void {
    this.stop();
    this.wanted = true;
    const rec = new this.Ctor();
    rec.lang = lang;
    rec.continuous = true;
    rec.interimResults = true;
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]!;
        if (r.isFinal) h.onFinal(r[0].transcript);
        else interim += r[0].transcript;
      }
      h.onInterim(interim);
    };
    rec.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return; // silence: keep listening
      this.wanted = false;
      h.onError(e.error);
    };
    rec.onend = () => {
      if (this.wanted && this.rec === rec) {
        try { rec.start(); return; } catch { /* fall through and stop */ }
      }
      this.rec = null;
      h.onInterim("");
      h.onEnd();
    };
    this.rec = rec;
    rec.start();
  }

  stop(): void {
    this.wanted = false;
    this.rec?.stop();
  }
}

export function createSpeechEngine(): SpeechEngine | null {
  const Ctor = recognitionCtor();
  return Ctor ? new BrowserSpeechEngine(Ctor) : null;
}

// --- spoken commands ------------------------------------------------------------------------
export const PARAGRAPH = "\n\n";

const COMMANDS: Record<DictationLang, [string[], string][]> = {
  "en-IN": [
    [["new paragraph", "next paragraph"], PARAGRAPH],
    [["new line", "next line"], "\n"],
    [["full stop", "period"], "."],
    [["comma"], ","],
    [["question mark"], "?"],
  ],
  "mr-IN": [
    [["नवीन परिच्छेद", "पुढील परिच्छेद", "नवा परिच्छेद"], PARAGRAPH],
    [["नवीन ओळ", "पुढील ओळ"], "\n"],
    [["पूर्णविराम", "पूर्ण विराम"], "."],
    [["स्वल्पविराम", "अल्पविराम"], ","],
    [["प्रश्नचिन्ह"], "?"],
  ],
  "hi-IN": [
    [["नया पैराग्राफ", "नया अनुच्छेद", "अगला पैराग्राफ"], PARAGRAPH],
    [["नई लाइन", "नई पंक्ति"], "\n"],
    [["पूर्ण विराम", "पूर्णविराम", "फुल स्टॉप"], "।"],
    [["अल्पविराम", "कॉमा"], ","],
    [["प्रश्नवाचक चिह्न", "प्रश्न चिह्न"], "?"],
  ],
};

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Turn spoken commands ("full stop", "नवीन परिच्छेद") into punctuation and paragraph breaks. */
export function applyCommands(text: string, lang: DictationLang): string {
  let out = ` ${text.trim()} `;
  for (const [phrases, symbol] of COMMANDS[lang]) {
    for (const phrase of phrases) {
      out = out.replace(new RegExp(`(^|\\s)${escapeRe(phrase)}(?=\\s|$)`, "giu"), `$1${symbol}`);
    }
  }
  //  (private use) marks a spoken command while spacing is tidied
  return out
    .replace(/\s*([.,?।])/g, "$1") // no space before punctuation
    .replace(/\s*(\n+)\s*/g, "$1")
    .replace(/[ \t]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/^ +| +$/g, ""); // keep leading/trailing line breaks: they are commands
}

/** Append a recognised chunk to the text so far, with sensible spacing. */
export function appendChunk(existing: string, chunk: string, lang: DictationLang): string {
  const piece = applyCommands(chunk, lang);
  if (!piece) return existing;
  if (!existing || existing.endsWith("\n") || /^[.,?।\n]/.test(piece)) return existing + piece;
  return `${existing} ${piece}`;
}

export function langForDraft(language: string): DictationLang {
  return language === "hi" ? "hi-IN" : language === "en" ? "en-IN" : "mr-IN";
}

/** Dictated text → editor paragraphs (blank line = new paragraph, single line break kept). */
export function textToParagraphs(text: string): { type: string; content: object[] }[] {
  return text.split(/\n\s*\n/).map((chunk) => chunk.trim()).filter(Boolean).map((chunk) => {
    const lines = chunk.split("\n");
    const content: object[] = [];
    lines.forEach((line, i) => {
      if (i) content.push({ type: "hardBreak" });
      if (line.trim()) content.push({ type: "text", text: line.trim() });
    });
    return { type: "paragraph", content };
  });
}
