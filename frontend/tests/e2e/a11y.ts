import type { Page } from "@playwright/test";

/**
 * A basic, dependency-free accessibility check (Phase 11, D-141). It covers the problems that are
 * easy to find by machine: page language, one main landmark, headings, names for form fields,
 * buttons, links and images, unique ids, no positive tabindex, and text colour contrast (WCAG AA).
 * It is NOT a full WCAG audit: keyboard use and a screen reader still need a person to check.
 */
export async function a11yProblems(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const problems: string[] = [];
    const visible = (el: Element) => {
      const s = getComputedStyle(el);
      const r = (el as HTMLElement).getBoundingClientRect();
      return s.display !== "none" && s.visibility !== "hidden" && r.width > 0 && r.height > 0;
    };
    const describe = (el: Element) => {
      const text = (el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 40);
      return `<${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ""}>${text ? ` "${text}"` : ""}`;
    };
    const nameOf = (el: Element): string => {
      const aria = el.getAttribute("aria-label");
      if (aria?.trim()) return aria.trim();
      const by = el.getAttribute("aria-labelledby");
      if (by) return by.split(/\s+/).map((id) => document.getElementById(id)?.textContent ?? "").join(" ").trim();
      if (el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement) {
        const labels = el.labels ? Array.from(el.labels).map((l) => l.textContent ?? "").join(" ").trim() : "";
        if (labels) return labels;
        return (el.getAttribute("title") ?? "").trim();
      }
      const imgAlt = Array.from(el.querySelectorAll("img[alt]")).map((i) => i.getAttribute("alt")).join(" ");
      return `${el.textContent ?? ""} ${imgAlt} ${el.getAttribute("title") ?? ""}`.trim();
    };

    const lang = document.documentElement.getAttribute("lang");
    if (!lang) problems.push("html has no lang attribute");
    const mains = document.querySelectorAll("main, [role=main]");
    if (mains.length !== 1) problems.push(`expected 1 main landmark, found ${mains.length}`);
    const h1s = Array.from(document.querySelectorAll("h1")).filter(visible);
    if (h1s.length !== 1) problems.push(`expected 1 visible h1, found ${h1s.length}`);
    let last = 0;
    for (const h of Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,h6")).filter(visible)) {
      const level = Number(h.tagName[1]);
      if (last && level > last + 1) problems.push(`heading level jumps from h${last} to h${level}: ${describe(h)}`);
      last = level;
    }
    for (const el of Array.from(document.querySelectorAll("input, select, textarea")).filter(visible)) {
      const type = el.getAttribute("type");
      if (type === "hidden" || type === "submit" || type === "button") continue;
      if (!nameOf(el)) problems.push(`form field without a label: ${describe(el)} name=${el.getAttribute("name") ?? ""}`);
    }
    for (const el of Array.from(document.querySelectorAll("button, a[href], [role=button]")).filter(visible)) {
      if (!nameOf(el)) problems.push(`button or link without a name: ${describe(el)}`);
    }
    for (const img of Array.from(document.querySelectorAll("img")).filter(visible)) {
      if (!img.hasAttribute("alt")) problems.push(`image without alt: ${img.getAttribute("src")}`);
    }
    const ids = new Map<string, number>();
    for (const el of Array.from(document.querySelectorAll("[id]"))) ids.set(el.id, (ids.get(el.id) ?? 0) + 1);
    for (const [id, n] of ids) if (n > 1) problems.push(`id "${id}" is used ${n} times`);
    for (const el of Array.from(document.querySelectorAll("[tabindex]"))) {
      if (Number(el.getAttribute("tabindex")) > 0) problems.push(`positive tabindex: ${describe(el)}`);
    }

    // contrast: every visible element that directly holds text
    const rgb = (c: string) => (c.match(/[\d.]+/g) ?? []).map(Number);
    const lum = ([r, g, b]: number[]) => {
      const f = (v: number) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
      return 0.2126 * f(r ?? 0) + 0.7152 * f(g ?? 0) + 0.0722 * f(b ?? 0);
    };
    const background = (el: Element | null): number[] => {
      for (let e = el; e; e = e.parentElement) {
        const c = rgb(getComputedStyle(e).backgroundColor);
        if (c.length >= 3 && (c.length < 4 || (c[3] ?? 1) > 0.9)) return c.slice(0, 3);
        if (getComputedStyle(e).backgroundImage !== "none") return [];
      }
      return [255, 255, 255];
    };
    const seen = new Set<string>();
    for (const el of Array.from(document.body.querySelectorAll("*")).filter(visible)) {
      const own = Array.from(el.childNodes).some((n) => n.nodeType === 3 && (n.textContent ?? "").trim());
      if (!own || el.closest("[aria-hidden=true]")) continue;
      const s = getComputedStyle(el);
      if (Number(s.opacity) < 1 || (el as HTMLButtonElement).disabled) continue;
      const fg = rgb(s.color);
      const bg = background(el);
      if (fg.length < 3 || bg.length < 3) continue;
      const [a, b] = [lum(fg) + 0.05, lum(bg) + 0.05];
      const ratio = Math.max(a, b) / Math.min(a, b);
      const size = parseFloat(s.fontSize);
      const large = size >= 24 || (size >= 18.66 && Number(s.fontWeight) >= 700);
      if (ratio < (large ? 3 : 4.5)) {
        const key = `${s.color} on ${bg.join(",")}`;
        if (!seen.has(key)) problems.push(`low contrast ${ratio.toFixed(2)}:1 (${key}): ${describe(el)}`);
        seen.add(key);
      }
    }
    return problems;
  });
}
