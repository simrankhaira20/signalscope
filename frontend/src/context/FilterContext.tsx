import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { Filters } from "../types";

const EMPTY_FILTERS: Filters = {
  source: null,
  signalType: null,
  topic: null,
  entityType: null,
  dateFrom: null,
  dateTo: null,
};

interface FilterContextValue {
  filters: Filters;
  setFilter: <K extends keyof Filters>(key: K, value: Filters[K]) => void;
  clearFilters: () => void;
  activeCount: number;
}

const FilterContext = createContext<FilterContextValue | null>(null);

export function FilterProvider({ children }: { children: ReactNode }) {
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);

  const setFilter = <K extends keyof Filters>(key: K, value: Filters[K]) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
  };

  const clearFilters = () => setFilters(EMPTY_FILTERS);

  const activeCount = useMemo(() => Object.values(filters).filter((v) => v !== null && v !== "").length, [filters]);

  return (
    <FilterContext.Provider value={{ filters, setFilter, clearFilters, activeCount }}>
      {children}
    </FilterContext.Provider>
  );
}

export function useFilters(): FilterContextValue {
  const ctx = useContext(FilterContext);
  if (!ctx) throw new Error("useFilters must be used within a FilterProvider");
  return ctx;
}
