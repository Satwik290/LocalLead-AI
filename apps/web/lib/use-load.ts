import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

/** Load a GET route; `reload` fetches it again. */
export function useLoad<T>(path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const reload = useCallback(
    () =>
      api<T>(path).then(
        (value) => {
          setData(value);
          setError("");
        },
        (e: Error) => setError(e.message),
      ),
    [path],
  );
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, reload };
}

export const words = (s: FormDataEntryValue | null) =>
  String(s ?? "")
    .split(",")
    .map((w) => w.trim())
    .filter(Boolean);
