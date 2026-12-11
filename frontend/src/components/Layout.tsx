import { NavLink, Outlet } from "react-router-dom";
import { useFilters } from "../context/FilterContext";
import "./Layout.css";

const NAV_ITEMS = [
  { to: "/", label: "Ecosystem Overview", end: true },
  { to: "/trends", label: "Trend Explorer" },
  { to: "/entities", label: "Entity Explorer" },
  { to: "/signals", label: "Signal Explorer" },
  { to: "/operations", label: "Data Operations" },
];

export function Layout() {
  const { filters, setFilter, clearFilters, activeCount } = useFilters();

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
          {activeCount > 0 ? (
            <>
              <span className="active-count">{activeCount} active filter{activeCount > 1 ? "s" : ""}</span>
              <button className="clear-btn" onClick={clearFilters}>
                Clear
              </button>
            </>
          ) : (
            <span className="no-filters">No filters applied</span>
          )}
        </div>
      </div>

      <main className="app-content">
        <Outlet />
      </main>
    </div>
  );
}
