import { describe, expect, it } from "vitest";

import { firstOfMonthInIndia, formatDate, formatINR, todayInIndia } from "./format";

describe("formatDate", () => {
  it("formats ISO calendar dates as DD-MM-YYYY without timezone shift", () => {
    expect(formatDate("2024-07-01")).toBe("01-07-2024");
  });
  it("formats Date objects", () => {
    expect(formatDate(new Date(2025, 0, 9))).toBe("09-01-2025");
  });
  it("returns empty string for invalid input", () => {
    expect(formatDate("not a date")).toBe("");
  });
});

describe("formatINR", () => {
  it("uses Indian digit grouping", () => {
    expect(formatINR(100000)).toBe("₹1,00,000");
    expect(formatINR(12345678)).toBe("₹1,23,45,678");
  });
  it("shows paise only when present", () => {
    expect(formatINR(1500.5)).toBe("₹1,500.50");
    expect(formatINR(1000)).toBe("₹1,000");
  });
});

describe("dates in India", () => {
  it("uses the Indian date even when it is still yesterday in UTC", () => {
    const justAfterMidnightIST = new Date("2026-12-02T19:00:00Z"); // 00:30 on 3 Dec in India
    expect(todayInIndia(justAfterMidnightIST)).toBe("2026-12-03");
    expect(firstOfMonthInIndia(new Date("2026-11-30T19:00:00Z"))).toBe("2026-12-01");
  });
});
