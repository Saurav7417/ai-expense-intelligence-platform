// Typed API client. The token lives in sessionStorage: it is cleared when the tab closes.
// Trade-off: any XSS could read it; an httpOnly cookie + CSRF protection is the stronger option.
const BASE = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/+$/, "");
const KEY = "ledgerlight.token";

export const tokenStore = {
  get: () => sessionStorage.getItem(KEY),
  set: (t: string) => sessionStorage.setItem(KEY, t),
  clear: () => sessionStorage.removeItem(KEY),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export function errorMessage(body: any, status: number): string {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) {
    const f = d[0];
    const field = Array.isArray(f.loc) ? f.loc.filter((x: string) => x !== "body").join(".") : "";
    return field ? `${field}: ${f.msg}` : f.msg;
  }
  return `Request failed (${status})`;
}

export async function api<T>(path: string, opts: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const t = tokenStore.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.body); }
  let res: Response;
  try { res = await fetch(BASE + path, { method: opts.method ?? "GET", headers, body }); }
  catch { throw new ApiError(0, "Can't reach the server. Check that the API is running."); }
  if (res.status === 204) return undefined as T;
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && t) { tokenStore.clear(); window.dispatchEvent(new Event("auth:expired")); }
    throw new ApiError(res.status, errorMessage(json, res.status));
  }
  return json as T;
}

export type Category = { id: number; slug: string; name: string };
export type Meta = { currency: string; categories: Category[]; payment_methods: string[]; llm_enabled: boolean; llm_provider: string };
export type Expense = {
  id: number; date: string; amount: number; merchant: string; description: string; payment_method: string;
  category: Category; category_source: string; category_confidence: number | null; needs_review: boolean;
};
export type ExpensePage = { items: Expense[]; total: number; page: number; page_size: number };
export type Dashboard = {
  month: string; label: string; previous_label: string; total: number; previous_total: number; transaction_count: number;
  compare: { basis: string; partial: boolean; days: number | null; current: number; previous: number; change: number; change_pct: number | null };
  categories: { category: string; name: string; total: number; count: number; share_pct: number }[];
  top_merchants: { merchant: string; total: number; count: number }[];
  budgets: { category: string; name: string; limit: number; spent: number; remaining: number; used_pct: number | null; over_budget: boolean }[];
  trend: { month: string; total: number }[];
  pace: { current: number[]; previous: number[]; days_in_month: number; today_day: number | null };
  needs_review_count: number;
};
export type Budget = { category: Category; monthly_limit: number; spent: number; remaining: number; used_pct: number | null };
export type ImportRow = {
  line: number; date: string | null; amount: number | null; merchant: string; description: string; payment_method: string;
  status: "ok" | "invalid" | "duplicate_existing" | "duplicate_in_file"; errors: string[];
  suggested_category: string | null; suggested_source: string | null; suggested_confidence: number | null; needs_review: boolean; include: boolean;
};
export type ImportPreview = { rows: ImportRow[]; total_rows: number; counts: Record<string, number>; llm_used: boolean; llm_error: string | null };
export type Ask = {
  supported: boolean; question: string; unsupported_reason: string | null; suggested_questions: string[];
  operation: string | null; plan: Record<string, unknown> | null; plan_source: "llm" | "rules" | null;
  computed_summary: string | null; facts: any; evidence: { id: number; date: string; amount: number; merchant: string; category: Category }[];
  ai_narrative: string | null; ai_notes: string[];
};
