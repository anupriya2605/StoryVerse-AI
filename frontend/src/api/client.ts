const TOKEN_KEY = "storyverse_token";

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
    res = await fetch(path, { ...fetchOpts, headers, signal: controller.signal });
  } catch (err: any) {
    if (err?.name === "AbortError") {
      throw new Error("Request timed out while waiting for the server. Please try again.");
    }
    throw new Error(err?.message || "Network connection failed.");
  } finally {
    window.clearTimeout(timer);
  }

  const text = await res.text();
  let data: any = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    const message = data?.detail || data?.message || `Request failed (${res.status})`;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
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
    res = await fetch(path, {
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

  if (!res.ok) {
    window.clearTimeout(timer);
    const errText = await res.text();
    let msg = `AI generation failed (${res.status})`;
    try {
      const parsed = JSON.parse(errText);
      msg = parsed?.detail || parsed?.message || msg;
    } catch {
      if (errText) msg = errText;
    }
    throw new Error(msg);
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
