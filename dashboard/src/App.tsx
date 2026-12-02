import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  LayoutDashboard,
  Map as MapIcon,
  RefreshCw,
  Settings,
  Truck,
} from "lucide-react";
import { useDashboardData } from "./hooks/useDashboardData";
import { AlertsPage } from "./pages/AlertsPage";
import { AnalyticsMLPage } from "./pages/AnalyticsMLPage";
import { BinMonitoringPage } from "./pages/BinMonitoringPage";
import { DigitalTwinPage } from "./pages/DigitalTwinPage";
import { FleetCollectionPage } from "./pages/FleetCollectionPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SettingsPage } from "./pages/SettingsPage";

const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "twin", label: "Digital Twin", icon: MapIcon },
  { id: "bins", label: "Bin Monitoring", icon: Cpu },
  { id: "fleet", label: "Fleet & Collection", icon: Truck },
  { id: "alerts", label: "Alerts", icon: AlertTriangle },
  { id: "analytics", label: "Analytics & ML", icon: BarChart3 },
  { id: "settings", label: "Settings", icon: Settings },
] as const;

export function App() {
  const [activeTab, setActiveTab] = useState<string>("overview");
  const { data, loading, backendError, lastUpdated, refresh } = useDashboardData(3000);

  const currentNav = NAV_ITEMS.find((n) => n.id === activeTab) ?? NAV_ITEMS[0];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <Activity size={22} color="#38bdf8" />
          <div>
            <div className="brand-title">Waste Intelligence</div>
            <div className="brand-sub">Smart-City Control Centre</div>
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
            Backend:{" "}
            <strong style={{ color: backendError ? "#fca5a5" : "#86efac" }}>
              {backendError ? "Disconnected" : data.health?.status.toUpperCase() ?? "Connecting"}
            </strong>
          </div>
          <div>
            Simulation:{" "}
            <strong style={{ color: data.simulation?.running ? "#86efac" : "#cbd5e1" }}>
              {data.simulation?.running ? "Running" : "Paused"}
            </strong>
          </div>
          <div>
            Last sync:{" "}
            {lastUpdated ? lastUpdated.toLocaleTimeString() : "—"}
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <h1>{currentNav.label}</h1>
            <p>
              Real-time ESP32 monitoring (BIN_01, BIN_02) + isolated virtual city simulation (SIM_01–08)
            </p>
          </div>

          <div className="topbar-status">
            <span
              className={
                backendError
                  ? "badge badge-red"
                  : data.health?.status === "ok"
                  ? "badge badge-green"
                  : "badge badge-amber"
              }
            >
              {backendError
                ? "API Offline"
                : `API ${data.health?.status.toUpperCase() ?? "Loading"}`}
            </span>
            <span
              className={
                data.health?.mqtt_connected ? "badge badge-green" : "badge badge-amber"
              }
            >
              MQTT {data.health?.mqtt_connected ? "Connected" : "Disconnected"}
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
                <strong>Backend connection error:</strong> {backendError}. Ensure FastAPI is
                running on <code>127.0.0.1:8000</code>.
              </div>
              <button className="btn btn-sm" onClick={() => void refresh()}>
                Retry
              </button>
            </div>
          )}

          {loading && !data.health && !backendError ? (
            <div className="empty-state">Loading Smart Waste Intelligence dashboard...</div>
          ) : (
            <>
              {activeTab === "overview" && (
                <OverviewPage data={data} onNavigate={setActiveTab} />
              )}
              {activeTab === "twin" && (
                <DigitalTwinPage data={data} onRefresh={refresh} />
              )}
              {activeTab === "bins" && <BinMonitoringPage data={data} />}
              {activeTab === "fleet" && (
                <FleetCollectionPage data={data} onRefresh={refresh} />
              )}
              {activeTab === "alerts" && <AlertsPage data={data} />}
              {activeTab === "analytics" && <AnalyticsMLPage data={data} />}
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
