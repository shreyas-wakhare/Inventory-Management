import { env } from "@/lib/env";
import type {
  ApiErrorDetails,
  ApiErrorPayload,
  HealthResponse,
  ValidationErrorDetail,
} from "@/types/api";

export class ApiClientError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly details: ApiErrorDetails;
  readonly traceId?: string;
  readonly fieldErrors: string[];

  constructor(
    message: string,
    status: number,
    options: {
      errorCode?: string;
      details?: ApiErrorDetails;
      traceId?: string;
    } = {},
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.errorCode = options.errorCode ?? "API_ERROR";
    this.details = options.details ?? {};
    this.traceId = options.traceId;
    this.fieldErrors = extractFieldErrors(options.details?.errors);
  }
}

function extractFieldErrors(errors?: ValidationErrorDetail[]): string[] {
  if (!Array.isArray(errors)) return [];
  return errors
    .map((err) => {
      const path = Array.isArray(err.loc)
        ? err.loc.filter((seg) => seg !== "body" && seg !== "query").join(".")
        : "";
      const msg = err.msg ?? "Invalid value";
      return path ? `${path}: ${msg}` : msg;
    })
    .filter(Boolean);
}

export type QueryParamValue = string | number | boolean | null | undefined;

export function buildQueryString(params: Record<string, QueryParamValue>): string {
  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) continue;
    const str = typeof value === "string" ? value.trim() : String(value);
    if (str === "") continue;
    searchParams.set(key, str);
  }
  const qs = searchParams.toString();
  return qs ? `?${qs}` : "";
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  query?: Record<string, QueryParamValue>;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, headers, query, ...rest } = options;
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const queryString = query ? buildQueryString(query) : "";
  const url = `${env.apiBaseUrl.replace(/\/+$/, "")}${normalizedPath}${queryString}`;

  let response: Response;
  try {
    response = await fetch(url, {
      cache: "no-store",
      ...rest,
      headers: {
        "Content-Type": "application/json",
        ...headers,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiClientError(
      "Unable to reach the backend API. Ensure FastAPI is running and CORS allows this origin.",
      0,
      { errorCode: "NETWORK_ERROR" },
    );
  }

  if (!response.ok) {
    let errorCode = `HTTP_${response.status}`;
    let errorMessage = `Request failed with status ${response.status}`;
    let details: ApiErrorDetails = {};
    let traceId = response.headers.get("x-trace-id") ?? undefined;

    try {
      const payload = (await response.json()) as Partial<ApiErrorPayload>;
      if (payload?.error) {
        if (payload.error.error_code) errorCode = payload.error.error_code;
        if (payload.error.message) errorMessage = payload.error.message;
        if (payload.error.details) details = payload.error.details;
        if (payload.error.trace_id) traceId = payload.error.trace_id;
      }
    } catch {
      // Non-JSON error response body
    }

    throw new ApiClientError(errorMessage, response.status, {
      errorCode,
      details,
      traceId,
    });
  }

  return (await response.json()) as T;
}

export function getBackendOrigin(): string {
  return env.apiBaseUrl.replace(/\/api\/v1\/?$/, "");
}

export async function fetchSystemHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const url = `${getBackendOrigin()}/health`;
  let response: Response;
  try {
    response = await fetch(url, { signal });
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiClientError("Backend API is unreachable.", 0, {
      errorCode: "NETWORK_ERROR",
    });
  }
  if (!response.ok) {
    throw new ApiClientError(`Health check failed (HTTP ${response.status}).`, response.status, {
      errorCode: `HTTP_${response.status}`,
    });
  }
  return (await response.json()) as HealthResponse;
}

export function toErrorMessage(err: unknown): string {
  if (err instanceof ApiClientError) return err.message;
  if (err instanceof Error) return err.message;
  return "An unexpected error occurred.";
}

export const apiClient = {
  get: <T>(path: string, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "GET" }),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "POST", body }),
  patch: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "PATCH", body }),
  delete: <T>(path: string, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "DELETE" }),
};
