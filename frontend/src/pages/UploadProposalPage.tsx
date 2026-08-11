import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiClient } from "../api/client";
import { useProjects } from "../store/project";
import { SectionCard, ErrorState } from "../components/ui";

export default function UploadProposalPage() {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [status, setStatus] = useState<"idle" | "uploading" | "starting">("idle");
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const { refreshProjects, setSelectedProjectId } = useProjects();
  const navigate = useNavigate();

  async function handleSubmit() {
    if (!file) return;
    setError(null);
    setStatus("uploading");
    try {
      const form = new FormData();
      form.append("file", file);
      if (name.trim()) form.append("name", name.trim());
      const uploadRes = await apiClient.post("/api/projects/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const projectId = uploadRes.data.project.id;

      setStatus("starting");
      await apiClient.post(`/api/projects/${projectId}/run`);

      await refreshProjects();
      setSelectedProjectId(projectId);
      navigate("/agent-activity");
    } catch (e: any) {
      setError(e?.response?.data?.detail ?? "Upload failed. Please try again.");
      setStatus("idle");
    }
  }

  return (
    <div className="flex flex-col gap-6 max-w-2xl">
      <div>
        <h1 className="text-xl font-semibold">Upload Proposal</h1>
        <p className="text-sm text-[var(--color-text-muted)]">
          Upload a project proposal PDF. The Project Analyzer Agent will read it, extract structured
          requirements, and the full multi-agent pipeline will run automatically.
        </p>
      </div>

      {error && <ErrorState message={error} />}

      <SectionCard title="Proposal PDF">
        <div
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const f = e.dataTransfer.files?.[0];
            if (f) setFile(f);
          }}
          className="cursor-pointer rounded-xl border-2 border-dashed border-[var(--color-border)] px-6 py-10 text-center hover:border-indigo-400"
        >
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf"
            className="hidden"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          {file ? (
            <p className="text-sm font-medium">{file.name}</p>
          ) : (
            <>
              <p className="text-sm font-medium">Click to choose a PDF, or drag and drop it here</p>
              <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                Sample proposals are in sample_data/proposals in the repo.
              </p>
            </>
          )}
        </div>

        <label className="mb-1 mt-4 block text-xs font-medium text-[var(--color-text-muted)]">
          Project name (optional, overrides the extracted name)
        </label>
        <input
          className="mb-4 w-full rounded-lg border border-[var(--color-border)] px-3 py-2 text-sm"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Leave blank to use the file name"
        />

        <button
          disabled={!file || status !== "idle"}
          onClick={handleSubmit}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          {status === "idle" && "Upload & Run Agent Pipeline"}
          {status === "uploading" && "Uploading..."}
          {status === "starting" && "Starting agent pipeline..."}
        </button>
      </SectionCard>
    </div>
  );
}
