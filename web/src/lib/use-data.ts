"use client";

import { useCallback, useEffect, useState } from "react";

type State<T> = { query?: unknown[]; data: T | null; error: string | null; loading: boolean };

/** Kichik so'rov hook'i: yuklash, xato, qayta yuklash. `deps` o'zgarsa qayta so'raydi. */
export function useData<T>(load: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<State<T>>({ data: null, error: null, loading: true });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let alive = true;
    load().then(
      (data) => alive && setState({ query: deps, data, error: null, loading: false }),
      (e: Error) => alive && setState({ query: deps, data: null, error: e.message, loading: false }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);

  const setData = useCallback((next: T | null | ((prev: T | null) => T | null)) => {
    setState((s) => ({ ...s, data: typeof next === "function" ? (next as (p: T | null) => T | null)(s.data) : next }));
  }, []);

  const current = state.query && state.query.length === deps.length && deps.every((d, i) => Object.is(d, state.query?.[i]));
  if (!current) return { data: null, error: null, loading: true, reload, setData };
  return { ...state, reload, setData };
}

/** Kiritishni kechiktirish (qidiruv uchun). */
export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}
