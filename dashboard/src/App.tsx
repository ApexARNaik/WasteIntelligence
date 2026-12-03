import { useState } from "react";
import {
  Activity,
  BarChart3,
  LayoutDashboard,
  Map as MapIcon,
  RefreshCw,
  Settings,
} from "lucide-react";
import { useDashboardData } from "./hooks/useDashboardData";
import { AnalyticsPage } from "./pages/AnalyticsMLPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SmartCityPage } from "./pages/DigitalTwinPage";

const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "smart-city", label: "Smart City", icon: MapIcon },
  { id: "analytics", label: "Analytics", icon: BarChart3 },
  { id: "settings", label: "Settings", icon: Settings },
] as const;

export function App() {
  const [activeTab, setActiveTab] = useState<string>("overview");
  const { data, loading, backendError, lastUpdated, refresh } = useDashboardData(3000);

  const isDisconnected = Boolean(backendError);
  const overallStatus = isDisconnected
    ? "Disconnected"
    : data.health?.status === "ok"
    ? "System Connected"
    : "Degraded (Broker Offline)";

  const statusBadgeClass = isDisconnected
    ? "badge badge-red"
    : data.health?.status === "ok"
    ? "badge badge-green"
    : "badge badge-amber";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <Activity size={22} color="#38bdf8" />
          <div>
            <div className="brand-title">Waste Intelligence</div>
            <div className="brand-sub">Municipal Control Centre</div>
          </div>
        </div>

        <nav className="nav-list" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={`nav-btn ${activeTab === item.id ? "active" : ""}`}
                onClick={() => setActiveTab(item.id)}
              >
                <Icon size={17} />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div>
            System:{" "}
            <strong style={{ color: isDisconnected ? "#fca5a5" : "#86efac" }}>
              {isDisconnected ? "Disconnected" : "Online"}
            </strong>
          </div>
          <div>
            City Simulation:{" "}
            <strong style={{ color: data.simulation?.running ? "#86efac" : "#cbd5e1" }}>
              {data.simulation?.running ? "Running" : "Paused"}
            </strong>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <h1>Waste Intelligence</h1>
            <p>Smart Waste Management System</p>
          </div>

          <div className="topbar-status">
            <span className={statusBadgeClass}>{overallStatus}</span>
            <span style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
              Last updated: {lastUpdated ? lastUpdated.toLocaleTimeString() : "—"}
            </span>
            <button className="btn btn-sm" onClick={() => void refresh()}>
              <RefreshCw size={13} /> Refresh
            </button>
          </div>
        </header>

        <main className="content">
          {backendError && (
            <div className="banner banner-error">
              <div>
                <strong>Backend disconnected:</strong> {backendError}. Displayed readings may be
                stale until connection to <code>127.0.0.1:8000</code> is restored.
              </div>
              <button className="btn btn-sm" onClick={() => void refresh()}>
                Retry
              </button>
            </div>
          )}

          {loading && !data.health && !backendError ? (
            <div className="empty-state">Loading Waste Intelligence Control Centre...</div>
          ) : (
            <>
              {activeTab === "overview" && (
                <OverviewPage
                  data={data}
                  isDisconnected={isDisconnected}
                  onNavigate={setActiveTab}
                />
              )}
              {activeTab === "smart-city" && (
                <SmartCityPage data={data} onRefresh={refresh} />
              )}
              {activeTab === "analytics" && <AnalyticsPage data={data} />}
              {activeTab === "settings" && (
                <SettingsPage data={data} onRefresh={refresh} />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
