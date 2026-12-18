const TOKEN_KEY = "storyverse_token";
const API_BASE = (
  ((import.meta as { env?: Record<string, string | undefined> }).env?.VITE_API_BASE_URL || "").trim()
).replace(/\/$/, "");

export function buildApiUrl(path?: string | null): string {
  const raw = (path || "").trim();
  if (!raw) return "";
  if (/^(?:https?:|blob:|data:)/i.test(raw) || !API_BASE) {
    return raw;
  }
  return raw.startsWith("/") ? `${API_BASE}${raw}` : `${API_BASE}/${raw}`;
}

function isHtmlPayload(text: string, contentType: string | null): boolean {
  const ct = (contentType || "").toLowerCase();
  if (ct.includes("text/html") || ct.includes("application/xhtml")) {
    return true;
  }
  const trimmed = text.trimStart().toLowerCase();
  return trimmed.startsWith("<!doctype html") || trimmed.startsWith("<html");
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export interface ApiRequestOptions extends RequestInit {
  timeoutMs?: number;
}

export async function apiFetch<T = any>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { timeoutMs = 45000, ...fetchOpts } = options;
  const token = getStoredToken();
  const headers = new Headers(fetchOpts.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(fetchOpts.body instanceof FormData) && !headers.has("Content-Type") && fetchOpts.body) {
    headers.set("Content-Type", "application/json");
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  let res: Response;
  try {
    res = await fetch(buildApiUrl(path), { ...fetchOpts, headers, signal: controller.signal });
  } catch (err: any) {
    if (err?.name === "AbortError") {
      throw new Error("Request timed out while waiting for the server. Please try again.");
    }
    throw new Error(err?.message || "Network connection failed.");
  } finally {
    window.clearTimeout(timer);
  }

  const contentType = res.headers.get("content-type");
  const text = await res.text();
  const htmlBody = isHtmlPayload(text, contentType);

  let data: any = {};
  let jsonParseFailed = false;
  if (text && !htmlBody) {
    try {
      data = JSON.parse(text);
    } catch {
      jsonParseFailed = true;
      data = { detail: text };
    }
  }

  if (!res.ok) {
    if (htmlBody) {
      throw new Error(`Backend API is unavailable (HTTP ${res.status}).`);
    }
    const message = data?.detail || data?.message || `Request failed (${res.status})`;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }

  if (res.status !== 204 && (htmlBody || jsonParseFailed)) {
    throw new Error(
      "Backend API is unavailable. Please ensure the StoryVerse server is running or configured."
    );
  }

  return data as T;
}

export async function apiStreamNdjson(
  path: string,
  body: any,
  onEvent: (event: any) => void,
  timeoutMs = 300000
): Promise<void> {
  const token = getStoredToken();
  const headers = new Headers({ "Content-Type": "application/json" });
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  let res: Response;
  try {
    res = await fetch(buildApiUrl(path), {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (err: any) {
    window.clearTimeout(timer);
    if (err?.name === "AbortError") {
      throw new Error("AI generation timed out. Try fewer chapters or a shorter length.");
    }
    throw new Error(err?.message || "Could not connect to AI generation service.");
  }

  const contentType = res.headers.get("content-type");
  if (!res.ok) {
    window.clearTimeout(timer);
    const errText = await res.text();
    if (isHtmlPayload(errText, contentType)) {
      throw new Error(`AI generation backend is unavailable (HTTP ${res.status}).`);
    }
    let msg = `AI generation failed (${res.status})`;
    try {
      const parsed = JSON.parse(errText);
      msg = parsed?.detail || parsed?.message || msg;
    } catch {
      if (errText) msg = errText;
    }
    throw new Error(msg);
  }

  if (isHtmlPayload("", contentType)) {
    window.clearTimeout(timer);
    throw new Error("AI generation backend is unavailable.");
  }

  const reader = res.body?.getReader();
  if (!reader) {
    window.clearTimeout(timer);
    throw new Error("Streaming response is unavailable in this browser.");
  }

  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (!line) continue;
        const parsed = JSON.parse(line);
        onEvent(parsed);
      }
    }
    if (buffer.trim()) {
      onEvent(JSON.parse(buffer.trim()));
    }
  } finally {
    window.clearTimeout(timer);
  }
}

export const api = {
  get: <T = any>(path: string, opts?: ApiRequestOptions) => apiFetch<T>(path, opts),
  post: <T = any>(path: string, body?: any, opts?: ApiRequestOptions) =>
    apiFetch<T>(path, {
      ...opts,
      method: "POST",
      body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    }),
  put: <T = any>(path: string, body?: any, opts?: ApiRequestOptions) =>
    apiFetch<T>(path, {
      ...opts,
      method: "PUT",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }),
  patch: <T = any>(path: string, body?: any, opts?: ApiRequestOptions) =>
    apiFetch<T>(path, {
      ...opts,
      method: "PATCH",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }),
  del: <T = any>(path: string, opts?: ApiRequestOptions) => apiFetch<T>(path, { ...opts, method: "DELETE" }),
};
