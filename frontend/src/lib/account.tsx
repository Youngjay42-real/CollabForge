"use client";

import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/lib/api";
import type { User } from "@/lib/domain";

type SessionResult = {
  access_token: string;
  expires_in: number;
  user: User;
};

type AccountContextValue = {
  token: string | null;
  user: User | null;
  loading: boolean;
  register: (email: string, password: string, username: string) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  applySession: (session: SessionResult) => void;
  setUser: (user: User) => void;
};

const AccountContext = createContext<AccountContextValue | null>(null);
const storageKey = "collabforge:account";

export function AccountProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  function clear() {
    setToken(null);
    setUser(null);
    try {
      localStorage.removeItem(storageKey);
    } catch {}
  }

  function applySession(session: SessionResult) {
    setToken(session.access_token);
    setUser(session.user);
    try {
      localStorage.setItem(storageKey, session.access_token);
    } catch {}
  }

  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = localStorage.getItem(storageKey);
    } catch {}
    if (!saved) {
      setLoading(false);
      return;
    }
    api<User>("/users/me", {}, saved)
      .then((account) => {
        setToken(saved);
        setUser(account);
      })
      .catch(clear)
      .finally(() => setLoading(false));
  }, []);

  async function register(email: string, password: string, username: string) {
    applySession(
      await api<SessionResult>("/auth/register", {
        method: "POST",
        body: JSON.stringify({ email, password, username }),
      }),
    );
  }

  async function login(email: string, password: string) {
    applySession(
      await api<SessionResult>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    );
  }

  return (
    <AccountContext.Provider
      value={{
        token,
        user,
        loading,
        register,
        login,
        logout: clear,
        applySession,
        setUser,
      }}
    >
      {children}
    </AccountContext.Provider>
  );
}

export function useAccount() {
  const account = useContext(AccountContext);
  if (!account) throw new Error("AccountProvider is missing.");
  return account;
}
