/**
 * Phonetic typing: English letters → Devanagari (Marathi/Hindi), e.g. "nyayalay" → "न्यायालय".
 * Our own small rule set (no third-party service, nothing leaves the browser).
 *
 * Casual spelling is ambiguous ("a" may be अ or आ, "t" may be त or ट, "n" may be न or ण), so we
 * build every reading (capped), and rank: words the user picked before, then words from a
 * Marathi word list, then the most literal reading.
 */
import { MARATHI_WORDS } from "./words";

type Unit =
  | { kind: "C"; options: string[]; nasal?: boolean } // consonant (or cluster)
  | { kind: "V"; options: VowelKey[] }
  | { kind: "S"; text: string }; // sign or other character

type VowelKey = "a" | "aa" | "i" | "ii" | "u" | "uu" | "e" | "ai" | "o" | "au" | "ri" | "a_ii" | "a_i";

const VOWEL: Record<VowelKey, [string, string]> = {
  // [independent, sign after a consonant]
  a: ["अ", ""], aa: ["आ", "ा"], i: ["इ", "ि"], ii: ["ई", "ी"], u: ["उ", "ु"], uu: ["ऊ", "ू"],
  e: ["ए", "े"], ai: ["ऐ", "ै"], o: ["ओ", "ो"], au: ["औ", "ौ"], ri: ["ऋ", "ृ"],
  // "ai" read as two sounds, e.g. "mumbai" → मुंबई
  a_ii: ["अई", "ई"], a_i: ["अइ", "इ"],
};

// Longest first. Each maps to the readings to try, most likely first.
const VOWEL_KEYS: [string, VowelKey[]][] = [
  ["aa", ["aa"]], ["ai", ["ai", "a_ii", "a_i"]], ["au", ["au"]], ["ou", ["au"]], ["ee", ["ii"]], ["ii", ["ii"]],
  ["oo", ["uu"]], ["uu", ["uu"]], ["A", ["aa"]], ["I", ["ii"]], ["U", ["uu"]], ["R", ["ri"]],
  ["a", ["a", "aa"]], ["i", ["i", "ii"]], ["u", ["u", "uu"]], ["e", ["e"]], ["o", ["o"]],
];

const CONSONANTS: [string, string[]][] = [
  ["ksh", ["क्ष"]], ["chh", ["छ"]], ["dny", ["ज्ञ"]], ["gny", ["ज्ञ"]], ["jny", ["ज्ञ"]],
  ["kh", ["ख"]], ["gh", ["घ"]], ["ch", ["च", "छ"]], ["jh", ["झ"]], ["Th", ["ठ"]], ["Dh", ["ढ"]],
  ["th", ["थ", "ठ"]], ["dh", ["ध", "ढ"]], ["ph", ["फ"]], ["bh", ["भ"]], ["Sh", ["ष"]], ["sh", ["श", "ष"]],
  ["x", ["क्ष"]], ["k", ["क"]], ["g", ["ग"]], ["c", ["च"]], ["j", ["ज"]], ["z", ["झ", "ज़"]],
  ["T", ["ट"]], ["D", ["ड"]], ["N", ["ण"]], ["L", ["ळ"]],
  ["t", ["त", "ट"]], ["d", ["द", "ड"]], ["n", ["न", "ण"]], ["p", ["प"]], ["f", ["फ"]], ["b", ["ब"]],
  ["m", ["म"]], ["y", ["य"]], ["r", ["र"]], ["l", ["ल", "ळ"]], ["v", ["व"]], ["w", ["व"]],
  ["s", ["स"]], ["h", ["ह"]], ["q", ["क"]],
];

const VIRAMA = "्";
const ANUSVARA = "ं";
const MAX_READINGS = 2048;

function tokenize(word: string): Unit[] {
  const units: Unit[] = [];
  let i = 0;
  outer: while (i < word.length) {
    if (word.startsWith("M", i) || word.startsWith(".n", i)) {
      const dot = word.startsWith(".n", i);
      units.push({ kind: "S", text: dot ? "ँ" : ANUSVARA });
      i += dot ? 2 : 1;
      continue;
    }
    if (word.startsWith("H", i)) { units.push({ kind: "S", text: "ः" }); i += 1; continue; }
    for (const [key, options] of VOWEL_KEYS) {
      if (word.startsWith(key, i)) { units.push({ kind: "V", options }); i += key.length; continue outer; }
    }
    for (const [key, options] of CONSONANTS) {
      if (word.startsWith(key, i)) {
        units.push({ kind: "C", options, nasal: key === "n" || key === "m" });
        i += key.length;
        continue outer;
      }
    }
    units.push({ kind: "S", text: word[i] ?? "" });
    i += 1;
  }
  // A word-final short "a" after a consonant is usually "ा" (e.g. "yancha" → यांचा)
  const last = units[units.length - 1];
  if (last?.kind === "V" && last.options.join() === "a,aa" && units[units.length - 2]?.kind === "C") {
    units[units.length - 1] = { kind: "V", options: ["aa", "a"] };
  }
  return units;
}

type Choice = string; // consonant text, a vowel key, ANUSVARA for nasal-as-anusvara, or sign text

function choicesFor(units: Unit[], index: number): Choice[] {
  const u = units[index]!;
  if (u.kind === "S") return [u.text];
  if (u.kind === "V") return u.options;
  // n / m before another consonant may be written as anusvara (sambandh → संबंध)
  const next = units[index + 1];
  const prev = units[index - 1];
  if (u.nasal && next?.kind === "C" && prev?.kind === "V") return [...u.options, ANUSVARA];
  return u.options;
}

function render(units: Unit[], picks: Choice[]): string {
  let out = "";
  let prevConsonant = false;
  units.forEach((u, i) => {
    const pick = picks[i]!;
    if (u.kind === "C" && pick !== ANUSVARA) {
      if (prevConsonant) out += VIRAMA;
      out += pick;
      prevConsonant = true;
    } else if (u.kind === "V") {
      const [independent, sign] = VOWEL[pick as VowelKey];
      out += prevConsonant ? sign : independent;
      prevConsonant = false;
    } else {
      out += pick;
      prevConsonant = false;
    }
  });
  return out;
}

/** Every reading of `word`, most literal first (capped at MAX_READINGS). */
export function readings(word: string): string[] {
  const units = tokenize(normaliseCase(word));
  const options = units.map((_, i) => choicesFor(units, i));
  let combos: Choice[][] = [[]];
  for (const opts of options) {
    const next: Choice[][] = [];
    for (const combo of combos) {
      for (const o of opts) {
        next.push([...combo, o]);
        if (next.length >= MAX_READINGS) break;
      }
      if (next.length >= MAX_READINGS) break;
    }
    combos = next;
  }
  const seen = new Set<string>();
  const out: string[] = [];
  for (const combo of combos) {
    const text = render(units, combo);
    if (!seen.has(text)) { seen.add(text); out.push(text); }
  }
  return out;
}

/** Phone keyboards capitalise the first letter; only inner capitals (T, D, N, L, Sh) are meaningful. */
function normaliseCase(word: string): string {
  return /[A-Z]/.test(word.slice(1)) ? word : word.toLowerCase();
}

/** Suggestions, best first. `learned` maps a typed word to the user's earlier choice. */
export function suggestions(word: string, learned: Record<string, string> = {}, limit = 6): string[] {
  if (!/^[A-Za-z.]+$/.test(word)) return [];
  const all = readings(word);
  const known = all.filter((w) => MARATHI_WORDS.has(w));
  const picked = learned[normaliseCase(word)];
  const ordered = [...(picked ? [picked] : []), ...known, ...all];
  return [...new Set(ordered)].slice(0, limit);
}

export function transliterate(word: string, learned: Record<string, string> = {}): string {
  return suggestions(word, learned, 1)[0] ?? word;
}

const LEARNED_KEY = "phonetic-learned";

export function loadLearned(): Record<string, string> {
  try {
    const raw = window.localStorage.getItem(LEARNED_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string>) : {};
  } catch {
    return {};
  }
}

export function rememberChoice(word: string, choice: string): void {
  try {
    const learned = loadLearned();
    learned[normaliseCase(word)] = choice;
    const entries = Object.entries(learned).slice(-500);
    window.localStorage.setItem(LEARNED_KEY, JSON.stringify(Object.fromEntries(entries)));
  } catch {
    /* private window or storage blocked: suggestions still work, just not remembered */
  }
}
