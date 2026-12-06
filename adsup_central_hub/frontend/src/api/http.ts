/** Shared fetch helpers for Adsup Central Hub frontend APIs. */

export async function apiRequestJson<T = any>(
  url: string,
  options: RequestInit = {},
): Promise<{ ok: boolean; status: number; data: T }> {
  const headers: Record<string, string> = {
    ...(options.body && !(options.body instanceof FormData)
      ? { 'Content-Type': 'application/json' }
      : {}),
    ...((options.headers as Record<string, string>) || {}),
  };
  const res = await fetch(url, {
    cache: 'no-store',
    ...options,
    headers,
  });
  let data: any = {};
  try {
    data = await res.json();
  } catch {
    data = {};
  }
  return { ok: res.ok, status: res.status, data: data as T };
}

export async function apiGet<T = any>(url: string): Promise<T> {
  const { ok, status, data } = await apiRequestJson<T>(url, { method: 'GET' });
  if (!ok) {
    throw new Error((data as any)?.detail || (data as any)?.error || `HTTP ${status}`);
  }
  return data;
}

export async function apiPost<T = any>(url: string, body?: unknown): Promise<T> {
  const { ok, status, data } = await apiRequestJson<T>(url, {
    method: 'POST',
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!ok) {
    throw new Error((data as any)?.detail || (data as any)?.error || `HTTP ${status}`);
  }
  return data;
}

export async function apiPut<T = any>(url: string, body?: unknown): Promise<T> {
  const { ok, status, data } = await apiRequestJson<T>(url, {
    method: 'PUT',
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!ok) {
    throw new Error((data as any)?.detail || (data as any)?.error || `HTTP ${status}`);
  }
  return data;
}

export async function apiPatch<T = any>(url: string, body?: unknown): Promise<T> {
  const { ok, status, data } = await apiRequestJson<T>(url, {
    method: 'PATCH',
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!ok) {
    throw new Error((data as any)?.detail || (data as any)?.error || `HTTP ${status}`);
  }
  return data;
}

export async function apiDelete<T = any>(url: string): Promise<T> {
  const { ok, status, data } = await apiRequestJson<T>(url, { method: 'DELETE' });
  if (!ok) {
    throw new Error((data as any)?.detail || (data as any)?.error || `HTTP ${status}`);
  }
  return data;
}
