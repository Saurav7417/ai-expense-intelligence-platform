import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, errorMessage, tokenStore } from "../api";

const reply = (status: number, body: unknown) => vi.fn().mockResolvedValue({ status, ok: status < 400, json: async () => body });
afterEach(() => vi.unstubAllGlobals());

describe("errorMessage", () => {
  it("uses a plain string detail", () => expect(errorMessage({ detail: "Nope" }, 400)).toBe("Nope"));
  it("formats FastAPI validation errors with the field name", () =>
    expect(errorMessage({ detail: [{ loc: ["body", "amount"], msg: "must be greater than 0" }] }, 422)).toBe("amount: must be greater than 0"));
  it("falls back to the status code", () => expect(errorMessage(null, 500)).toBe("Request failed (500)"));
});

describe("api()", () => {
  it("sends the bearer token and JSON body", async () => {
    tokenStore.set("tok123");
    const f = reply(200, { ok: 1 }); vi.stubGlobal("fetch", f);
    await api("/api/x", { method: "POST", body: { a: 1 } });
    const [, init] = f.mock.calls[0];
    expect(init.headers.Authorization).toBe("Bearer tok123");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe('{"a":1}');
  });
  it("throws ApiError carrying the server message", async () => {
    vi.stubGlobal("fetch", reply(409, { detail: "An account with this email already exists" }));
    await expect(api("/api/auth/register")).rejects.toMatchObject({ status: 409, message: "An account with this email already exists" });
  });
  it("on 401 with a stored token: clears it and announces expiry", async () => {
    tokenStore.set("old"); const spy = vi.fn(); window.addEventListener("auth:expired", spy);
    vi.stubGlobal("fetch", reply(401, { detail: "Not authenticated" }));
    await expect(api("/api/expenses")).rejects.toBeInstanceOf(ApiError);
    expect(tokenStore.get()).toBeNull(); expect(spy).toHaveBeenCalled();
    window.removeEventListener("auth:expired", spy);
  });
  it("a failed login (no token stored) does not fire the expiry event", async () => {
    const spy = vi.fn(); window.addEventListener("auth:expired", spy);
    vi.stubGlobal("fetch", reply(401, { detail: "Incorrect email or password" }));
    await expect(api("/api/auth/login", { method: "POST", body: {} })).rejects.toThrow("Incorrect email or password");
    expect(spy).not.toHaveBeenCalled(); window.removeEventListener("auth:expired", spy);
  });
  it("returns undefined for 204", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ status: 204, ok: true }));
    expect(await api("/api/expenses/1", { method: "DELETE" })).toBeUndefined();
  });
  it("gives a helpful message when the server is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api("/api/meta")).rejects.toMatchObject({ status: 0, message: expect.stringContaining("Can't reach the server") });
  });
});
