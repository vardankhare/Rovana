"use client";

import React, { createContext, useContext, useState, useEffect, useCallback } from "react";
import { UserProfile } from "@/types";
import { api } from "@/services/api";

interface AuthContextType {
  user: UserProfile | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (user: UserProfile, token: string, keepSignedIn?: boolean) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const logout = useCallback(() => {
    const activeToken =
      token ||
      (typeof window !== "undefined"
        ? localStorage.getItem("rovana_token") || sessionStorage.getItem("rovana_token")
        : null);
    if (activeToken && typeof window !== "undefined" && typeof fetch === "function") {
      void api.logoutSession(activeToken).catch(() => {});
    }
    setUser(null);
    setToken(null);
    try {
      localStorage.removeItem("rovana_user");
      localStorage.removeItem("rovana_token");
      sessionStorage.removeItem("rovana_user");
      sessionStorage.removeItem("rovana_token");
    } catch (e) {
      console.error("Error clearing user session:", e);
    }
  }, [token]);

  const login = useCallback((newUser: UserProfile, newToken: string, keepSignedIn = true) => {
    if (!newToken || !newUser) return;
    setUser(newUser);
    setToken(newToken);
    try {
      const storage = keepSignedIn ? localStorage : sessionStorage;
      const otherStorage = keepSignedIn ? sessionStorage : localStorage;
      otherStorage.removeItem("rovana_user");
      otherStorage.removeItem("rovana_token");
      storage.setItem("rovana_user", JSON.stringify(newUser));
      storage.setItem("rovana_token", newToken);
    } catch (e) {
      console.error("Error saving user session:", e);
    }
  }, []);

  // Validate stored JWT against backend /auth/me on mount
  useEffect(() => {
    let isMounted = true;

    async function validateSession() {
      try {
        const storage = localStorage.getItem("rovana_token") ? localStorage : sessionStorage;
        const storedToken = storage.getItem("rovana_token");
        const storedUser = storage.getItem("rovana_user");

        if (!storedToken || !storedUser) {
          if (isMounted) setIsLoading(false);
          return;
        }

        // Hydrate optimistically while checking signature/expiry with backend
        setToken(storedToken);
        setUser(JSON.parse(storedUser));

        const res = await api.getCurrentUser();
        if (isMounted) {
          if (res.authenticated && res.user) {
            setUser(res.user);
            storage.setItem("rovana_user", JSON.stringify(res.user));
          } else {
            logout();
          }
        }
      } catch {
        // Token expired, invalid, or rejected by backend -> safely clear session
        if (isMounted) logout();
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    validateSession();

    const handleAuthExpired = () => {
      logout();
    };
    window.addEventListener("rovana:auth-expired", handleAuthExpired);
    return () => {
      isMounted = false;
      window.removeEventListener("rovana:auth-expired", handleAuthExpired);
    };
  }, [logout]);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!user && !!token,
        isLoading,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
};
