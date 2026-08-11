import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../store/auth";

export default function LoginPage() {
  const { login, loading, token } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("admin@raci-system.com");
  const [password, setPassword] = useState("Admin@12345");
  const [error, setError] = useState<string | null>(null);

  if (token) return <Navigate to="/" replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await login(email, password);
      navigate("/");
    } catch {
      setError("Invalid email or password.");
    }
  }

  return (
    <div className="flex h-screen items-center justify-center bg-[var(--color-bg)]">
      <form onSubmit={onSubmit} className="card w-full max-w-sm p-8">
        <div className="mb-6 text-center">
          <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-600 text-lg font-bold text-white">R</div>
          <h1 className="text-lg font-semibold">RACI Multi-Agent System</h1>
          <p className="text-sm text-[var(--color-text-muted)]">AI-Powered Project Assignment</p>
        </div>
        {error && <div className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>}
        <label className="mb-1 block text-xs font-medium text-[var(--color-text-muted)]">Email</label>
        <input
          className="mb-3 w-full rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          type="email"
          required
        />
        <label className="mb-1 block text-xs font-medium text-[var(--color-text-muted)]">Password</label>
        <input
          className="mb-5 w-full rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          type="password"
          required
        />
        <button
          type="submit"
          disabled={loading}
          className="w-full rounded-lg bg-indigo-600 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          {loading ? "Signing in..." : "Sign in"}
        </button>
        <p className="mt-4 text-center text-xs text-[var(--color-text-muted)]">
          Seeded admin: admin@raci-system.com / Admin@12345
        </p>
      </form>
    </div>
  );
}
