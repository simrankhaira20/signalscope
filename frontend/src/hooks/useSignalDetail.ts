import { useState } from "react";
import { api } from "../api";
import type { SignalDetail } from "../types";

// Shared by every page that can open a signal's detail panel (Signal
// Explorer's list, Entity Explorer's related signals, a relationship's
// supporting evidence) so the fetch/loading/error handling lives in one
// place instead of being re-implemented per page.
export function useSignalDetail() {
  const [selected, setSelected] = useState<SignalDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function open(signalId: string) {
    setLoading(true);
    setError(null);
    api
      .signalDetail(signalId)
      .then(setSelected)
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }

  function close() {
    setSelected(null);
    setError(null);
  }

  return { selected, loading, error, open, close };
}
