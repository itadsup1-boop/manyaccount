import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import {
  apiRequestJson,
  clearAuthToken,
  getAuthToken,
  setAuthToken,
} from '../api/http';

export interface UserProfile {
  username: string;
  name: string;
  role: 'admin' | 'user';
  is_active?: boolean;
  drive_folder_id?: string;
  sheet_id?: string;
  owned_channels?: string[];
  created_at?: string;
  updated_at?: string;
  last_login?: string;
}

interface AuthContextType {
  user: UserProfile | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  isAdmin: boolean;
  login: (username: string, password: string) => Promise<UserProfile>;
  register: (username: string, name: string, password: string) => Promise<UserProfile>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<UserProfile | null>;
  updateProfile: (patch: {
    name?: string;
    drive_folder_id?: string;
    sheet_id?: string;
  }) => Promise<UserProfile>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

const AUTH_STORAGE_KEY = 'adsup_hub_auth_user';

function readCachedUser(): UserProfile | null {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.username === 'string' && parsed.username.trim()) {
      return parsed as UserProfile;
    }
    // Discard legacy Google-only cached records lacking username
    localStorage.removeItem(AUTH_STORAGE_KEY);
    return null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(() => readCachedUser());
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const persistUser = useCallback((next: UserProfile | null) => {
    setUser(next);
    try {
      if (next) {
        localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(next));
      } else {
        localStorage.removeItem(AUTH_STORAGE_KEY);
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

  const refreshUser = useCallback(async (): Promise<UserProfile | null> => {
    try {
      const { ok, data } = await apiRequestJson<{ user?: UserProfile }>('/api/auth/me', {
        method: 'GET',
      });
      if (ok && data?.user) {
        persistUser(data.user);
        return data.user;
      }
      clearAuthToken();
      persistUser(null);
      return null;
    } catch {
      return null;
    }
  }, [persistUser]);

  useEffect(() => {
    let active = true;
    (async () => {
      const hasCached = !!readCachedUser() || !!getAuthToken();
      if (!hasCached) {
        // Still check HttpOnly session cookie in case user refreshed in same browser
        await refreshUser();
      } else {
        await refreshUser();
      }
      if (active) setIsLoading(false);
    })();
    return () => {
      active = false;
    };
  }, [refreshUser]);

  useEffect(() => {
    const onUnauthorized = () => {
      clearAuthToken();
      persistUser(null);
    };
    window.addEventListener('adsup:unauthorized', onUnauthorized);
    return () => window.removeEventListener('adsup:unauthorized', onUnauthorized);
  }, [persistUser]);

  const login = async (username: string, password: string): Promise<UserProfile> => {
    const { ok, data } = await apiRequestJson<{
      token?: string;
      user?: UserProfile;
      error?: string;
      detail?: string;
    }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username: username.trim(), password }),
    });
    if (!ok || !data?.user) {
      throw new Error(data?.error || data?.detail || 'Tên tài khoản hoặc mật khẩu không đúng.');
    }
    if (data.token) setAuthToken(data.token);
    persistUser(data.user);
    return data.user;
  };

  const register = async (
    username: string,
    name: string,
    password: string,
  ): Promise<UserProfile> => {
    const { ok, data } = await apiRequestJson<{
      token?: string;
      user?: UserProfile;
      error?: string;
      detail?: string;
    }>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        username: username.trim(),
        name: name.trim(),
        password,
      }),
    });
    if (!ok || !data?.user) {
      throw new Error(data?.error || data?.detail || 'Không thể đăng ký tài khoản.');
    }
    if (data.token) setAuthToken(data.token);
    persistUser(data.user);
    return data.user;
  };

  const logout = async (): Promise<void> => {
    try {
      await apiRequestJson('/api/auth/logout', { method: 'POST' });
    } catch {
      // Best-effort server cookie clear
    }
    clearAuthToken();
    persistUser(null);
  };

  const updateProfile = async (patch: {
    name?: string;
    drive_folder_id?: string;
    sheet_id?: string;
  }): Promise<UserProfile> => {
    const { ok, data } = await apiRequestJson<{
      user?: UserProfile;
      error?: string;
      detail?: string;
    }>('/api/auth/profile', {
      method: 'PUT',
      body: JSON.stringify(patch),
    });
    if (!ok || !data?.user) {
      throw new Error(data?.error || data?.detail || 'Không lưu được thông tin tài khoản.');
    }
    persistUser(data.user);
    return data.user;
  };

  const changePassword = async (
    currentPassword: string,
    newPassword: string,
  ): Promise<void> => {
    const { ok, data } = await apiRequestJson<{
      token?: string;
      user?: UserProfile;
      error?: string;
      detail?: string;
    }>('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
    if (!ok) {
      throw new Error(data?.error || data?.detail || 'Không thể đổi mật khẩu.');
    }
    if (data?.token) setAuthToken(data.token);
    if (data?.user) persistUser(data.user);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: !!user,
        isAdmin: user?.role === 'admin',
        login,
        register,
        logout,
        refreshUser,
        updateProfile,
        changePassword,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
