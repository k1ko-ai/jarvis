/** Fetch wrapper: one error format, session token from memory, workspace header. */

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

type Listener = (error: ApiError) => void;

let sessionToken: string | null = null;
const authListeners = new Set<Listener>();

export function setSessionToken(token: string | null): void {
  sessionToken = token;
}

export function getSessionToken(): string | null {
  return sessionToken;
}

const networkListeners = new Set<() => void>();

/** Called when a request cannot reach the laptop at all (Phase 3M: the offline check starts at once). */
export function onNetworkError(listener: () => void): () => void {
  networkListeners.add(listener);
  return () => networkListeners.delete(listener);
}

/** Called on 401 (session gone) and 423 (locked) so the auth layer can react. */
export function onAuthError(listener: Listener): () => void {
  authListeners.add(listener);
  return () => authListeners.delete(listener);
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  workspaceId?: string | null;
  auth?: boolean;
  signal?: AbortSignal;
}

const GATEWAY_ERRORS = new Set([502, 503, 504]);

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.auth !== false && sessionToken) headers.Authorization = `Bearer ${sessionToken}`;
  if (options.workspaceId) headers["X-Workspace-Id"] = options.workspaceId;

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    networkListeners.forEach((listener) => listener());
    throw new ApiError(0, "network", "Network error");
  }
  if (response.status === 204) return undefined as T;

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const err = (payload as { error?: { code?: string; message?: string; details?: Record<string, unknown> } } | null)?.error;
    // The backend always answers errors with a JSON envelope. A bare 502/503/504 comes from something in
    // between (the dev server's proxy while the backend is stopped): the backend is unreachable (R1-13).
    if (!err && GATEWAY_ERRORS.has(response.status)) {
      networkListeners.forEach((listener) => listener());
      throw new ApiError(0, "network", "Network error");
    }
    const error = new ApiError(response.status, err?.code ?? "internal_error", err?.message ?? response.statusText, err?.details ?? {});
    const sessionGone = response.status === 401 && error.code === "unauthorized";
    if (options.auth !== false && (sessionGone || response.status === 423)) {
      authListeners.forEach((listener) => listener(error));
    }
    throw error;
  }
  return payload as T;
}
