import { createContext, useContext, useState, useCallback, type ReactNode } from "react";
import { apiClient } from "../api/client";
import type { User } from "../api/types";

interface AuthContextValue {
  user: User | null;
  token: string | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("raci_token"));
  const [user, setUser] = useState<User | null>(() => {
    const raw = localStorage.getItem("raci_user");
    return raw ? (JSON.parse(raw) as User) : null;
  });
  const [loading, setLoading] = useState(false);

  const login = useCallback(async (email: string, password: string) => {
    setLoading(true);
    try {
      const res = await apiClient.post("/api/auth/login", { email, password });
      const { access_token, user: loggedInUser } = res.data;
      localStorage.setItem("raci_token", access_token);
      localStorage.setItem("raci_user", JSON.stringify(loggedInUser));
      setToken(access_token);
      setUser(loggedInUser);
    } finally {
      setLoading(false);
    }
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem("raci_token");
    localStorage.removeItem("raci_user");
    setToken(null);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, token, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
