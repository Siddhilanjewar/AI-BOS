import { createContext, useContext, useState, useCallback, useEffect, type ReactNode } from "react";
import { apiClient } from "../api/client";
import type { Project } from "../api/types";
import { useAuth } from "./auth";

interface ProjectContextValue {
  projects: Project[];
  selectedProjectId: number | null;
  setSelectedProjectId: (id: number | null) => void;
  refreshProjects: () => Promise<void>;
  loading: boolean;
}

const ProjectContext = createContext<ProjectContextValue | null>(null);

export function ProjectProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectIdState] = useState<number | null>(() => {
    const raw = localStorage.getItem("raci_selected_project");
    return raw ? Number(raw) : null;
  });
  const [loading, setLoading] = useState(false);

  const setSelectedProjectId = useCallback((id: number | null) => {
    setSelectedProjectIdState(id);
    if (id !== null) localStorage.setItem("raci_selected_project", String(id));
    else localStorage.removeItem("raci_selected_project");
  }, []);

  const refreshProjects = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const res = await apiClient.get<Project[]>("/api/projects");
      setProjects(res.data);
      setSelectedProjectIdState((current) => {
        if (current && res.data.some((p) => p.id === current)) return current;
        return res.data.length > 0 ? res.data[0].id : null;
      });
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (token) refreshProjects();
  }, [token, refreshProjects]);

  return (
    <ProjectContext.Provider value={{ projects, selectedProjectId, setSelectedProjectId, refreshProjects, loading }}>
      {children}
    </ProjectContext.Provider>
  );
}

export function useProjects() {
  const ctx = useContext(ProjectContext);
  if (!ctx) throw new Error("useProjects must be used within ProjectProvider");
  return ctx;
}
