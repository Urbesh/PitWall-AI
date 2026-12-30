import { useState, useEffect, type ReactNode } from "react";
// Each keyed panel owns one request. Changing its key unmounts it and cancels stale work.
export function Load<T>({
  get,
  children,
}: {
  get: (s: AbortSignal) => Promise<T>;
  children: (value: T) => ReactNode;
}) {
  const [result, setResult] = useState<{ value: T } | { error: string }>();
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    get(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setResult({ value });
      })
      .catch((error) => {
        if (!controller.signal.aborted) setResult({ error: error.message });
      });
    return () => controller.abort();
  }, [attempt]);
  if (!result)
    return (
      <div className="notice" role="status">
        Loading race data…
      </div>
    );
  if ("error" in result)
    return (
      <div className="notice" role="alert">
        {result.error}{" "}
        <button
          onClick={() => {
            setResult(undefined);
            retry(attempt + 1);
          }}
        >
          Retry
        </button>
      </div>
    );
  return children(result.value);
}
