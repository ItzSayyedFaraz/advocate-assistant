import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderRoute } from "../test/render";

function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

afterEach(() => vi.unstubAllGlobals());

describe("HomePage system status", () => {
  it("shows a loading state first", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    await renderRoute("/");
    expect(screen.getByRole("status")).toHaveTextContent("Checking services…");
  });

  it("shows real health results from the API", async () => {
    const fetchMock = vi.fn(() =>
      jsonResponse({ status: "ok", version: "0.0.0-phase0", checks: { database: "ok", pgvector: "ok", redis: "ok" } }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await renderRoute("/");
    expect(await screen.findByText("All services are running")).toBeInTheDocument();
    expect(screen.getByText("Database")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/health/", expect.objectContaining({ method: "GET" }));
  });

  it("treats 503 as a degraded (not failed) response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => jsonResponse({ status: "degraded", version: "x", checks: { database: "ok", redis: "error" } }, 503)),
    );
    await renderRoute("/");
    expect(await screen.findByText("Some services are not available")).toBeInTheDocument();
    expect(screen.getByText("Not reachable")).toBeInTheDocument();
  });

  it("shows an error with retry when the server is unreachable", async () => {
    const fetchMock = vi.fn((...args: unknown[]) => Promise.reject(new TypeError(`Failed to fetch ${String(args[0])}`)));
    vi.stubGlobal("fetch", fetchMock);
    await renderRoute("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the server");
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
    const healthCalls = fetchMock.mock.calls.filter((args: unknown[]) => args[0] === "/api/v1/health/");
    expect(healthCalls).toHaveLength(2);
  });
});

describe("routing", () => {
  it("shows the not-found page for unknown URLs", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    await renderRoute("/does-not-exist");
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });
});
