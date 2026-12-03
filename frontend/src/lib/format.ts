/** India formatting helpers: dates DD-MM-YYYY, currency ₹ with Indian digit grouping. */

const pad = (n: number): string => String(n).padStart(2, "0");

/**
 * Format a date as DD-MM-YYYY.
 * A plain "YYYY-MM-DD" string is treated as a calendar date (no timezone shift).
 */
export function formatDate(value: Date | string): string {
  if (typeof value === "string") {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (match) return `${match[3]}-${match[2]}-${match[1]}`;
    value = new Date(value);
  }
  if (Number.isNaN(value.getTime())) return "";
  return `${pad(value.getDate())}-${pad(value.getMonth() + 1)}-${value.getFullYear()}`;
}

const inrWhole = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});
const inrPaise = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** ₹1,00,000 for whole rupees; ₹1,500.50 when paise are present. */
export function formatINR(amount: number): string {
  return Number.isInteger(amount) ? inrWhole.format(amount) : inrPaise.format(amount);
}

const INDIA_DATE = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });

/** Today's date in India as YYYY-MM-DD (same "today" as the server; never the UTC date). */
export function todayInIndia(now: Date = new Date()): string {
  return INDIA_DATE.format(now);
}

export function firstOfMonthInIndia(now: Date = new Date()): string {
  return `${todayInIndia(now).slice(0, 8)}01`;
}

const INDIA_TIME = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false });

/** "17:30" in India time. */
export function timeInIndia(iso: string): string {
  return INDIA_TIME.format(new Date(iso));
}

/** India calendar date (YYYY-MM-DD) of an instant. */
export function dateInIndia(iso: string): string {
  return INDIA_DATE.format(new Date(iso));
}

/** "08-12-2026 17:30" (India time). */
export function formatDateTime(iso: string): string {
  return `${formatDate(dateInIndia(iso))} ${timeInIndia(iso)}`;
}
