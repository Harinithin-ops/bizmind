const hosted = process.env.NEXT_PUBLIC_BIZMIND_HOSTED === "1";
const proxy = process.env.NEXT_PUBLIC_BIZMIND_API_PROXY === "1";
const apiOrigin = proxy ? "" : process.env.NEXT_PUBLIC_API_URL || (hosted ? "" : "http://localhost:8000");
export const workspaceApiAvailable = proxy || Boolean(apiOrigin);
export const healthHref = proxy ? "/api/health" : apiOrigin + "/health";

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  if (!workspaceApiAvailable) throw new ApiError(503, "The hosted workspace API is not configured.");
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(fileHref(path), { ...options, headers, credentials: "include", cache: "no-store" });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, "Could not reach the workspace API. Check your connection and try again.");
  }
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    const detail = failure.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => [item.loc?.at(-1), item.msg].filter(Boolean).join(" ")).join(". ")
      : typeof detail === "string" ? detail : "";
    throw new ApiError(response.status, message || "The request could not be completed.");
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });
export const fileHref = (path: string) => apiOrigin + "/api" + path;

export type Company = { id: string; name: string; email: string; industry: string; status: string; note: string; profile: Record<string,string|number>; llm_enabled: boolean; verified?: boolean };
export type Person = { id: string; name: string; email: string; role: string; company: Company | null };
export type Member = Omit<Person, "company"> & { verified: boolean; eligible?: boolean; platform_admin?: boolean };
export type Column = { name: string; type: string; missing: number; invalid: number; distinct: number };
export type Issue = { type: string; count?: number; column?: string; rows?: number[]; candidates?: string[]; removed?: boolean };
export type Quality = { rows?: number; processed?: number; valid?: number; missing?: number; invalid?: number; duplicates?: number; score?: number; issues?: Issue[]; sheets?: string[]; sheet?: string; processing_ms?: number };
export type Version = { id: string; dataset_id: string; filename: string; created_at: string; status: string; schema: Column[]; mappings: Record<string,string>; options: {drop_duplicates?: boolean; day_first?: boolean | null; sheet?: string}; quality: Quality; error: string };
export type Dataset = {id: string; name: string; category_id: string | null; description: string; created_at: string; versions: Version[]};
export type Category = {id: string; name: string};
export type Filters = { start: string | null; end: string | null; category: string | null; segment: string | null };
export const blankFilters: Filters = {start: null, end: null, category: null, segment: null};
export type Point = Record<string, string | number | null> & {period: string};
export type Group = Record<string, string | number | null> & {label: string};
export type Forecast = {status: string; reason: string; model?: string; mae?: number; rmse?: number; mape?: number | null; validation_months?: number; points?: {period: string; value: number; lower: number; upper: number}[]};
export type Recommendation = { title: string; problem: string; evidence: string; explanation: string; action: string; benefit: string; confidence: string; limitations: string };
export type NumericColumn = {name: string; count: number; missing: number; minimum: number | null; average: number | null; maximum: number | null};
export type Analytics = {
  metrics: Record<string,{label: string; value: number | null; reason: string}>;
  trends: Point[]; groups: Record<string,Group[]>; forecasts: Record<string,Forecast>;
  anomalies: { metric: string; period: string; value: number; baseline: number }[];
  recommendations: Recommendation[]; churn: {status: string; reason: string; model?: string; auc?: number; scored_customers?: number; high_risk?: number};
  currency: string | null; rows: number; limitations: string[];
  numeric_columns?: NumericColumn[];
};
export type Report = {id: string; version_id: string; format: string; status: string; created_at: string; filters: Filters};
export type Notice = {id: string; title: string; message: string; level: string; created_at: string; read: boolean};
export type WorkspaceSnapshot = {datasets: Dataset[]; categories: Category[]; notifications: Notice[]; reports: Report[]; mappings: string[]};
export type ChatMessage = {id: string; role: string; content: string; evidence: {computed_answer?: string; table?: Record<string,string|number|null>[]; currency?: string; currency_columns?: string[]}};
export type Relation = { id?: string; left_id: string; right_id: string; left_column: string; right_column: string; left_name?: string; right_name?: string };
export type Relations = {confirmed: Relation[]; suggestions: Relation[]};

export function format(value: number | null | undefined, currency?: string | null, short = false) {
  if (value == null) return "—";
  const opts: Intl.NumberFormatOptions = { maximumFractionDigits: short ? 1 : 2 };
  if (short && Math.abs(value) >= 1000) opts.notation = "compact";
  if (currency && /^[a-z]{3}$/i.test(currency)) Object.assign(opts, {style: "currency", currency, currencyDisplay: "narrowSymbol"});
  const rendered = new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", opts).format(value);
  return currency === "$" ? "$" + rendered : rendered;
}

export const asDate = (value: string) => new Date(value).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
export const monthName = (period: string) => new Date(period + "-01T12:00:00Z").toLocaleDateString("en-US", {month: "short", timeZone: "UTC"});
