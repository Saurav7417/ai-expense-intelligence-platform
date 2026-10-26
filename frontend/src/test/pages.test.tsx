import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppProvider } from "../ctx";
import Auth from "../pages/Auth";
import Dashboard from "../pages/Dashboard";

const META = { currency: "INR", categories: [], payment_methods: ["card"], llm_enabled: false, llm_provider: "none" };
function mockFetch(routes: Record<string, (init?: RequestInit) => { status: number; body: unknown }>) {
  const f = vi.fn(async (url: string, init?: RequestInit) => {
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (!key) return { status: 404, ok: false, json: async () => ({ detail: "no route " + url }) };
    const r = routes[key](init); return { status: r.status, ok: r.status < 400, json: async () => r.body };
  });
  vi.stubGlobal("fetch", f); return f;
}
const wrap = (ui: JSX.Element) => render(<MemoryRouter><AppProvider>{ui}</AppProvider></MemoryRouter>);
afterEach(() => vi.unstubAllGlobals());

describe("Auth page", () => {
  it("shows the server's error for wrong credentials and does not store a token", async () => {
    mockFetch({ "/api/meta": () => ({ status: 200, body: META }), "/api/auth/login": () => ({ status: 401, body: { detail: "Incorrect email or password" } }) });
    wrap(<Auth />);
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co"); await userEvent.type(screen.getByLabelText(/Password/), "whatever1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password");
    expect(sessionStorage.getItem("ledgerlight.token")).toBeNull();
  });
  it("stores the token after a successful login", async () => {
    mockFetch({ "/api/meta": () => ({ status: 200, body: META }), "/api/auth/login": () => ({ status: 200, body: { access_token: "jwt-abc" } }),
      "/api/auth/me": () => ({ status: 200, body: { id: 1, email: "a@b.co", is_demo: false } }) });
    wrap(<Auth />);
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co"); await userEvent.type(screen.getByLabelText(/Password/), "whatever1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(sessionStorage.getItem("ledgerlight.token")).toBe("jwt-abc"));
  });
  it("registration enforces the 8 character minimum in the form", async () => {
    mockFetch({ "/api/meta": () => ({ status: 200, body: META }) });
    wrap(<Auth />);
    await userEvent.click(screen.getByRole("button", { name: "Create an account" }));
    expect(screen.getByLabelText(/Password/)).toHaveAttribute("minLength", "8");
  });
});

const DASH = {
  month: "2026-10", label: "October 2026", previous_label: "September 2026", total: 60466.5, previous_total: 63017.5, transaction_count: 36,
  compare: { basis: "first 25 days of each period", partial: true, days: 25, current: 60466.5, previous: 52140, change: 8326.5, change_pct: 16 },
  categories: [], top_merchants: [], budgets: [], trend: [{ month: "2026-10", total: 60466.5 }],
  pace: { current: [1, 2], previous: [1, 2, 3], days_in_month: 31, today_day: 2 }, needs_review_count: 3,
};
describe("Dashboard", () => {
  it("states the like-for-like basis instead of comparing a partial month with a full one", async () => {
    sessionStorage.setItem("ledgerlight.token", "t");
    mockFetch({ "/api/meta": () => ({ status: 200, body: META }), "/api/auth/me": () => ({ status: 200, body: { id: 1, email: "a@b.co", is_demo: false } }),
      "/api/dashboard": () => ({ status: 200, body: DASH }) });
    wrap(<Dashboard />);
    expect(await screen.findByText(/more than the same 25 days of September 2026/)).toBeInTheDocument();
    expect(screen.getByText(/September 2026 in full/)).toBeInTheDocument();
    expect(screen.getByText("3 categories need review")).toBeInTheDocument();
  });
  it("shows an error with retry when the API fails", async () => {
    mockFetch({ "/api/meta": () => ({ status: 200, body: META }), "/api/dashboard": () => ({ status: 500, body: { detail: "Server exploded" } }) });
    wrap(<Dashboard />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Server exploded");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
