import { useCallback, useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { useProjects } from "../store/project";

interface Options {
  pollMs?: number;
}

export function useProjectData<T>(pathBuilder: (projectId: number) => string, options: Options = {}) {
  const { selectedProjectId } = useProjects();
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    if (selectedProjectId === null) {
      setData(null);
      return;
    }
    setError(null);
    try {
      const res = await apiClient.get<T>(pathBuilder(selectedProjectId));
      setData(res.data);
    } catch (e: any) {
      if (e?.response?.status !== 404) {
        setError(e?.response?.data?.detail ?? "Failed to load data.");
      } else {
        setData(null);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedProjectId]);

  useEffect(() => {
    setLoading(true);
    fetchData().finally(() => setLoading(false));
  }, [fetchData]);

  useEffect(() => {
    if (!options.pollMs) return;
    const id = setInterval(fetchData, options.pollMs);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options.pollMs, fetchData]);

  return { data, loading, error, selectedProjectId, refetch: fetchData };
}
