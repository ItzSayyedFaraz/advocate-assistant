import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, type Page } from "@playwright/test";

const HERE = dirname(fileURLToPath(import.meta.url));
const EMAIL_DIR = join(HERE, "..", "..", "..", "backend", ".e2e_emails");

/** Find the newest email sent to `to` and return the first link in it containing `path`. */
export async function linkFromEmail(to: string, path: string): Promise<string> {
  let link: string | undefined;
  await expect
    .poll(() => {
      const files = readdirSync(EMAIL_DIR)
        .map((name) => join(EMAIL_DIR, name))
        .sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs);
      for (const file of files) {
        const text = readFileSync(file, "utf8");
        if (!text.includes(`To: ${to}`)) continue;
        const match = new RegExp(`https?://[^\\s]*${path.replace(/[/?]/g, "\\$&")}[^\\s]*`).exec(text);
        if (match) {
          link = match[0];
          return true;
        }
      }
      return false;
    }, { timeout: 10_000 })
    .toBe(true);
  // Emails point at FRONTEND_URL (5173); tests run on 5174 — keep only path + query.
  const url = new URL(link!);
  return url.pathname + url.search;
}

export const PASSWORD = "Synthetic-Pass-2024!";

export async function login(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: /^Welcome,/ })).toBeVisible();
}

/** Fast setup through the API (same cookies as the page): verified advocate with a chamber, logged in. */
export async function advocateWithChamber(page: Page, name: string, chamber: string): Promise<string> {
  const email = `${name.toLowerCase().replace(/\W+/g, ".")}.${Date.now()}@example.test`;
  const req = page.request;
  await req.get("/api/v1/auth/csrf/");
  const csrf = async () => (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const post = async (path: string, data: object) => {
    const r = await req.post(path, { data, headers: { "X-CSRFToken": await csrf() } });
    expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
    return r;
  };
  await post("/api/v1/auth/signup/", { email, password: PASSWORD, full_name: name, account_type: "advocate", preferred_language: "en" });
  const token = new URL(`http://x${await linkFromEmail(email, "/verify-email")}`).searchParams.get("token")!;
  await post("/api/v1/auth/verify-email/", { token });
  await post("/api/v1/auth/login/", { email, password: PASSWORD });
  await post("/api/v1/chambers/", { name: chamber, city: "Pune" });
  return email;
}

export function isoDate(offsetDays: number): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function ddmmyyyy(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}-${m}-${y}`;
}
