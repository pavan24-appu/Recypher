"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

export function useApi<T>(path: string | null, query?: Record<string, string | number | undefined | null>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const qKey = JSON.stringify(query ?? {});
  const seq = useRef(0);

  const load = useCallback(async () => {
    if (!path) return;
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const d = await api<T>(path, { query: JSON.parse(qKey) });
      if (id === seq.current) setData(d);
    } catch (e) {
      if (id === seq.current) setError(e instanceof ApiError ? e : new ApiError(0, "network", "Network error"));
    } finally {
      if (id === seq.current) setLoading(false);
    }
  }, [path, qKey]);

  useEffect(() => { void load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}
