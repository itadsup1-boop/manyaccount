/** Shared fetch helpers and session token management for Adsup Central Hub frontend APIs. */

const AUTH_TOKEN_KEY = 'adsup_hub_auth_token';

export function getAuthToken(): string {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setAuthToken(token: string): void {
  try {
    if (token) {
      localStorage.setItem(AUTH_TOKEN_KEY, token);
    } else {
      localStorage.removeItem(AUTH_TOKEN_KEY);
    }
  } catch {
    // Ignore storage quota / private-mode errors
  }
}

export function clearAuthToken(): void {
  try {
    localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // Ignore storage errors
  }
}

export function getAuthHeaders(): Record<string, string> {
  const token = getAuthToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function apiRequestJson<T = any>(
  url: string,
  options: RequestInit = {},
): Promise<{ ok: boolean; status: number; data: T }> {
  const headers: Record<string, string> = {
    ...getAuthHeaders(),
    ...(options.body && !(options.body instanceof FormData)
      ? { 'Content-Type': 'application/json' }
      : {}),
    ...((options.headers as Record<string, string>) || {}),
  };
  const res = await fetch(url, {
    cache: 'no-store',
    credentials: 'same-origin',
    ...options,
    headers,
  });
  let data: any = {};
  try {
    data = await res.json();
  } catch {
    data = {};
  }
  if (
    res.status === 401 &&
    !url.startsWith('/api/auth/login') &&
    !url.startsWith('/api/auth/register')
  ) {
    clearAuthToken();
    window.dispatchEvent(new Event('adsup:unauthorized'));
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
