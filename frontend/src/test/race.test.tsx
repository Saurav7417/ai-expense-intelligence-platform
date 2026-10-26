import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppProvider } from "../ctx";
import Expenses from "../pages/Expenses";

const META = { currency: "INR", categories: [], payment_methods: ["card"], llm_enabled: false, llm_provider: "none" };
const item = { id: 1, date: "2026-10-01", amount: 10, merchant: "StaleRow", description: "", payment_method: "card",
  category: { id: 1, slug: "other", name: "Other" }, category_source: "user", category_confidence: null, needs_review: false };
afterEach(() => vi.unstubAllGlobals());

describe("Expenses: out-of-order responses", () => {
  it("a slow, older response must not overwrite the newer filtered result", async () => {
    let releaseFirst!: () => void;
    const firstGate = new Promise<void>((r) => (releaseFirst = r));
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const ok = (body: unknown) => ({ status: 200, ok: true, json: async () => body });
      if (url.includes("/api/meta")) return ok(META);
      calls.push(url);
      if (!url.includes("q=")) { await firstGate; return ok({ items: [item], total: 1, page: 1, page_size: 15 }); } // slow, unfiltered
      return ok({ items: [], total: 0, page: 1, page_size: 15 });                                                   // fast, filtered
    }));
    render(<MemoryRouter><AppProvider><Expenses /></AppProvider></MemoryRouter>);
    await waitFor(() => expect(calls.some((u) => !u.includes("q="))).toBe(true));       // initial request is now in flight
    await userEvent.type(screen.getByLabelText("Search"), "zzz");
    expect(await screen.findByText("No expenses match")).toBeInTheDocument();           // filtered answer arrived first
    releaseFirst();                                                                      // now the stale one finally lands
    await new Promise((r) => setTimeout(r, 100));
    expect(screen.queryByText("StaleRow")).toBeNull();
    expect(screen.getByText("No expenses match")).toBeInTheDocument();
  });
});
