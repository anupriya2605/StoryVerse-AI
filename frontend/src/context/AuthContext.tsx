import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getStoredToken, setStoredToken } from "../api/client";
import { User } from "../types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  isCreator: boolean;
  isAdmin: boolean;
  login: (identifier: string, password: string) => Promise<User>;
  signup: (payload: {
    email: string;
    username: string;
    display_name: string;
    password: string;
    role?: string;
    preferred_language: string;
  }) => Promise<User>;
  logout: () => void;
  refreshUser: () => Promise<void>;
  setUserDirect: (user: User, token?: string) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const refreshUser = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.get<{ user: User }>("/api/auth/me");
      if (res?.user && typeof res.user === "object" && "id" in res.user) {
        setUser(res.user);
      } else {
        setStoredToken(null);
        setUser(null);
      }
    } catch {
      setStoredToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const login = async (identifier: string, password: string): Promise<User> => {
    const res = await api.post<{ access_token: string; user: User }>("/api/auth/login", {
      identifier,
      password,
    });
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  const signup = async (payload: {
    email: string;
    username: string;
    display_name: string;
    password: string;
    role?: string;
    preferred_language: string;
  }): Promise<User> => {
    const res = await api.post<{ access_token: string; user: User }>("/api/auth/signup", payload);
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  const logout = () => {
    setStoredToken(null);
    setUser(null);
  };

  const setUserDirect = (nextUser: User, token?: string) => {
    if (token) setStoredToken(token);
    setUser(nextUser);
  };

  const isCreator = Boolean(user);
  const isAdmin = Boolean(user && user.role === "admin");

  return (
    <AuthContext.Provider
      value={{ user, loading, isCreator, isAdmin, login, signup, logout, refreshUser, setUserDirect }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
