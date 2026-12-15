import { NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import { useFilters } from "../context/FilterContext";
import "./Layout.css";

const NAV_ITEMS = [
  { to: "/", label: "Ecosystem Overview", end: true },
  { to: "/trends", label: "Trend Explorer" },
  { to: "/entities", label: "Entity Explorer" },
  { to: "/signals", label: "Signal Explorer" },
  { to: "/operations", label: "Data Operations" },
];

// Source/type/date filters are threaded through every page that queries
// signals directly (Signal Explorer, the Recent Signals feed), but most
// of Overview and all of Trend Explorer read pre-aggregated Gold
// snapshots that are corpus-wide by construction -- re-filtering them
// per request isn't how this architecture works (see docs/architecture.md
// on why Gold exists at all). Rather than silently ignore the filter bar
// on those pages, say so.
const FILTER_SCOPE_NOTE: Record<string, string> = {
  "/": "Totals, source distribution, top entities, and trending topics below are corpus-wide — only the Recent Signals feed honors these filters.",
  "/trends": "Every chart and table on this page is a corpus-wide Gold snapshot and does not respond to these filters.",
  "/entities": "An entity profile shows that entity's full history regardless of these filters.",
};

export function Layout() {
  const { filters, setFilter, clearFilters, activeCount } = useFilters();
  const location = useLocation();
  const scopeNote = location.pathname.startsWith("/entities")
    ? FILTER_SCOPE_NOTE["/entities"]
    : FILTER_SCOPE_NOTE[location.pathname];
  // searchParams holds page-local filters (topic, entity_id, q on Signal
  // Explorer) that aren't in the shared FilterContext -- "Clear" should
  // reset all of them together, not just the global source/type/date
  // filters, or a user would see "No filters applied" while a topic or
  // entity filter is still silently narrowing the page underneath it.
  const [searchParams, setSearchParams] = useSearchParams();

  function clearEverything() {
    clearFilters();
    setSearchParams(new URLSearchParams());
  }

  const pageLocalFilterCount = ["topic", "entity_id", "q"].filter((k) => searchParams.get(k)).length;
  const totalActiveCount = activeCount + pageLocalFilterCount;

  return (
    <div className="layout">
      <header className="masthead">
        <div>
          <h1>SignalScope</h1>
          <div className="tagline">From scattered signals to ecosystem intelligence</div>
        </div>
        <nav className="main-nav">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "active" : "")}>
              {item.label}
            </NavLink>
          ))}
        </nav>
      </header>

      <div className="filter-bar">
        <div className="filter-group">
          <select value={filters.source ?? ""} onChange={(e) => setFilter("source", e.target.value || null)}>
            <option value="">All sources</option>
            {["gdelt", "huggingface", "github", "hackernews", "openalex", "arxiv", "bluesky"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <select value={filters.signalType ?? ""} onChange={(e) => setFilter("signalType", e.target.value || null)}>
            <option value="">All types</option>
            {["news", "model", "repo", "discussion", "paper", "social_post"].map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
          <input
            type="date"
            value={filters.dateFrom ?? ""}
            onChange={(e) => setFilter("dateFrom", e.target.value || null)}
            aria-label="From date"
          />
          <input
            type="date"
            value={filters.dateTo ?? ""}
            onChange={(e) => setFilter("dateTo", e.target.value || null)}
            aria-label="To date"
          />
        </div>
        <div className="filter-status">
          {totalActiveCount > 0 ? (
            <>
              <span className="active-count">
                {totalActiveCount} active filter{totalActiveCount > 1 ? "s" : ""}
              </span>
              <button className="clear-btn" onClick={clearEverything}>
                Clear
              </button>
            </>
          ) : (
            <span className="no-filters">No filters applied</span>
          )}
        </div>
      </div>
      {scopeNote && totalActiveCount > 0 && <div className="filter-scope-note">{scopeNote}</div>}

      <main className="app-content">
        <Outlet />
      </main>
    </div>
  );
}
