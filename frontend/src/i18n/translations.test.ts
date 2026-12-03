import { describe, expect, it } from "vitest";

import en from "./locales/en.json";
import mr from "./locales/mr.json";

function keys(obj: object, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" ? keys(v as object, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

// All app source files as raw text (Vite glob import), excluding tests.
const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../**/*.test.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("translation files", () => {
  const enKeys = new Set(keys(en));

  it("Marathi has exactly the same keys as English", () => {
    expect(keys(mr).sort()).toEqual([...enKeys].sort());
  });

  it("no translation is empty", () => {
    const values = (o: object): string[] =>
      Object.values(o).flatMap((v) => (typeof v === "object" ? values(v as object) : [String(v)]));
    expect([...values(en), ...values(mr)].every((v) => v.trim().length > 0)).toBe(true);
  });

  it("every literal t(\"key\") used in the code exists", () => {
    const used = new Set<string>();
    for (const text of Object.values(sources)) {
      for (const match of text.matchAll(/\bt\("([a-zA-Z0-9_.]+)"/g)) used.add(match[1]!);
    }
    // Plural keys are stored as key_one / key_other.
    const missing = [...used].filter((k) => !enKeys.has(k) && !enKeys.has(`${k}_other`));
    expect(missing).toEqual([]);
  });
});
