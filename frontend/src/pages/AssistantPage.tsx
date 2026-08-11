import { useState, type FormEvent } from "react";
import { apiClient } from "../api/client";
import { useProjects } from "../store/project";
import { SectionCard } from "../components/ui";

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  citations?: string[];
}

export default function AssistantPage() {
  const { selectedProjectId, projects } = useProjects();
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      role: "assistant",
      text: "Ask me about this project's requirements, skill matches, RACI assignments, or why a specific employee (e.g. E103) was or wasn't selected. I answer only from the actual proposal text and stored agent decisions.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const question = input.trim();
    if (!question) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: question }]);
    setLoading(true);
    try {
      const res = await apiClient.post("/api/assistant/query", {
        question,
        project_id: selectedProjectId,
      });
      setMessages((m) => [...m, { role: "assistant", text: res.data.answer, citations: res.data.citations }]);
    } catch {
      setMessages((m) => [...m, { role: "assistant", text: "Sorry, I couldn't answer that right now." }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex h-full flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">AI Assistant</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Grounded in RAG-retrieved proposal excerpts and this project's real agent/audit records
          ({projects.find((p) => p.id === selectedProjectId)?.name ?? "no project selected"}).
        </p>
      </div>

      <SectionCard title="Conversation">
        <div className="flex max-h-[55vh] flex-col gap-3 overflow-y-auto pr-1">
          {messages.map((m, i) => (
            <div key={i} className={`max-w-2xl rounded-xl px-4 py-2.5 text-sm ${m.role === "user" ? "self-end bg-indigo-600 text-white" : "self-start bg-slate-100"}`}>
              <p className="whitespace-pre-wrap">{m.text}</p>
              {m.citations && m.citations.length > 0 && (
                <ul className="mt-1.5 list-disc pl-4 text-xs opacity-80">
                  {m.citations.map((c, ci) => <li key={ci}>{c}</li>)}
                </ul>
              )}
            </div>
          ))}
          {loading && <div className="self-start rounded-xl bg-slate-100 px-4 py-2.5 text-sm text-[var(--color-text-muted)]">Thinking...</div>}
        </div>
      </SectionCard>

      <form onSubmit={onSubmit} className="flex gap-2">
        <input
          className="flex-1 rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="e.g. Why wasn't E102 selected as primary for API Development?"
        />
        <button type="submit" disabled={loading} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50">
          Send
        </button>
      </form>
    </div>
  );
}
