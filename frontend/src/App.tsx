import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import { StatusBanner } from "./components/StatusBanner";
import { KeysPage } from "./pages/KeysPage";
import { MemoriesPage } from "./pages/MemoriesPage";
import { PointersPage } from "./pages/PointersPage";
import { SearchPage } from "./pages/SearchPage";
import type { SessionResponse } from "./types/api";

type Tab = "memories" | "search" | "keys" | "pointers";

export const App: React.FC = () => {
  const [session, setSession] = useState<SessionResponse | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [tab, setTab] = useState<Tab>("memories");

  const [apiKeyInput, setApiKeyInput] = useState("");
  const [signingIn, setSigningIn] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);

  const checkExistingSession = useCallback(async () => {
    setCheckingSession(true);
    try {
      const stats = await api.getStats();
      setSession({
        namespace_id: stats.namespace_id,
        key_id: "",
        expires_at: "",
      });
    } catch {
      setSession(null);
    } finally {
      setCheckingSession(false);
    }
  }, []);

  useEffect(() => {
    void checkExistingSession();
  }, [checkExistingSession]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!apiKeyInput.trim()) return;
    setSigningIn(true);
    setLoginError(null);
    try {
      const sess = await api.createSession(apiKeyInput.trim());
      setApiKeyInput("");
      setSession(sess);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSigningIn(false);
    }
  };

  const handleLogout = async () => {
    try {
      await api.deleteSession();
    } catch {
      // Ignore network errors on logout; clear client session state
    }
    setSession(null);
  };

  const handleUnauthorized = useCallback(() => {
    setSession(null);
    setLoginError("Your session expired or was revoked. Please sign in again.");
  }, []);

  if (checkingSession) {
    return (
      <div className="login-shell">
        <div className="login-card">
          <h1>Memora</h1>
          <p className="muted">Checking active session...</p>
        </div>
      </div>
    );
  }

  if (!session) {
    return (
      <div className="login-shell">
        <div className="login-card">
          <h1>Memora Dashboard</h1>
          <p className="muted">
            Sign in with your namespace API key. Credentials are exchanged for an HttpOnly session
            cookie and never stored in browser storage.
          </p>
          {loginError ? (
            <StatusBanner
              kind="error"
              message={loginError}
              onDismiss={() => setLoginError(null)}
            />
          ) : null}
          <form className="page-stack" onSubmit={(e) => void handleLogin(e)}>
            <label className="field">
              <span>API Key</span>
              <input
                type="password"
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                placeholder="memora_..."
                autoComplete="off"
                required
              />
            </label>
            <button type="submit" className="btn btn-primary" disabled={signingIn}>
              {signingIn ? "Signing in..." : "Start Session"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <span className="brand">Memora</span>
          <span className="muted ns-label">ns: {session.namespace_id}</span>
        </div>
        <nav className="nav-tabs" aria-label="Primary navigation">
          {(["memories", "search", "keys", "pointers"] as Tab[]).map((t) => (
            <button
              key={t}
              type="button"
              className={`nav-tab ${tab === t ? "active" : ""}`}
              onClick={() => setTab(t)}
            >
              {t.charAt(0).toUpperCase() + t.slice(1)}
            </button>
          ))}
        </nav>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => void handleLogout()}>
          Sign Out
        </button>
      </header>

      <main className="main-content">
        {tab === "memories" ? <MemoriesPage onUnauthorized={handleUnauthorized} /> : null}
        {tab === "search" ? <SearchPage onUnauthorized={handleUnauthorized} /> : null}
        {tab === "keys" ? (
          <KeysPage
            currentKeyId={session.key_id || null}
            onUnauthorized={handleUnauthorized}
          />
        ) : null}
        {tab === "pointers" ? <PointersPage onUnauthorized={handleUnauthorized} /> : null}
      </main>
    </div>
  );
};
