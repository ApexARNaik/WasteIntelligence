import type {
  BinDetailResponse,
  BinSummary,
  SimulatedBinOut,
  SimulationStateOut,
} from "../types/api";

export type SelectedMapBin =
  | { kind: "physical"; binId: string }
  | { kind: "simulated"; binId: string };

interface CityTwinMapProps {
  simulation: SimulationStateOut;
  physicalBins: BinSummary[];
  binDetails: Record<string, BinDetailResponse>;
  selected: SelectedMapBin | null;
  onSelect: (sel: SelectedMapBin) => void;
}

function riskFillColor(risk: string | null | undefined, offline = false): string {
  if (offline) return "#64748b";
  switch (risk) {
    case "LOW":
      return "#16a34a";
    case "MEDIUM":
      return "#d97706";
    case "HIGH":
      return "#dc2626";
    default:
      return "#64748b";
  }
}

export function CityTwinMap({
  simulation,
  physicalBins,
  binDetails,
  selected,
  onSelect,
}: CityTwinMapProps) {
  const nodeMap = new Map(simulation.road_nodes.map((n) => [n.node_id, n]));
  const physMap = new Map(physicalBins.map((b) => [b.bin_id, b]));

  return (
    <div>
      <div className="svg-map-container">
        <svg
          viewBox="0 0 1000 600"
          width="100%"
          height="auto"
          role="img"
          aria-label="Illustrative fictional city waste collection map"
        >
          {/* Fictional city background sectors */}
          <rect x="0" y="0" width="1000" height="600" fill="#0f172a" rx="8" />
          <g opacity="0.22" fill="#1e293b" stroke="#334155" strokeWidth="1">
            <rect x="40" y="40" width="160" height="520" rx="10" />
            <rect x="220" y="40" width="210" height="240" rx="10" />
            <rect x="220" y="340" width="210" height="220" rx="10" />
            <rect x="450" y="40" width="210" height="240" rx="10" />
            <rect x="450" y="340" width="210" height="220" rx="10" />
            <rect x="680" y="40" width="280" height="520" rx="10" />
          </g>

          {/* Header disclaimer inside SVG */}
          <text x="20" y="24" fill="#94a3b8" fontSize="12" fontWeight="600">
            VIRTUAL CITY DIGITAL TWIN (ILLUSTRATIVE COORDINATES — NOT REAL GPS)
          </text>

          {/* Road segments */}
          {simulation.road_edges.map((edge) => {
            const u = nodeMap.get(edge.from_node);
            const v = nodeMap.get(edge.to_node);
            if (!u || !v) return null;
            return (
              <g key={`${edge.from_node}-${edge.to_node}`}>
                <line
                  x1={u.x}
                  y1={u.y}
                  x2={v.x}
                  y2={v.y}
                  stroke="#334155"
                  strokeWidth="12"
                  strokeLinecap="round"
                />
                <line
                  x1={u.x}
                  y1={u.y}
                  x2={v.x}
                  y2={v.y}
                  stroke="#475569"
                  strokeWidth="1.5"
                  strokeDasharray="6 6"
                />
              </g>
            );
          })}

          {/* Active truck routes */}
          {simulation.trucks.map((truck) => {
            if (truck.route.length < 2) return null;
            const points = truck.route.map((wp) => `${wp.x},${wp.y}`).join(" ");
            const stroke = truck.truck_id === "TRUCK_01" ? "#38bdf8" : "#a78bfa";
            return (
              <polyline
                key={`route-${truck.truck_id}`}
                points={points}
                fill="none"
                stroke={stroke}
                strokeWidth="3.5"
                strokeDasharray="8 5"
                opacity="0.9"
              />
            );
          })}

          {/* Road intersection dots */}
          {simulation.road_nodes.map((node) => (
            <circle
              key={node.node_id}
              cx={node.x}
              cy={node.y}
              r={4}
              fill="#64748b"
            />
          ))}

          {/* Depot */}
          <g transform={`translate(${simulation.depot.x}, ${simulation.depot.y})`}>
            <rect
              x="-26"
              y="-22"
              width="52"
              height="44"
              rx="6"
              fill="#1d4ed8"
              stroke="#93c5fd"
              strokeWidth="2"
            />
            <text
              x="0"
              y="-3"
              textAnchor="middle"
              fill="#ffffff"
              fontSize="10"
              fontWeight="700"
            >
              DEPOT
            </text>
            <text
              x="0"
              y="11"
              textAnchor="middle"
              fill="#dbeafe"
              fontSize="8.5"
            >
              Unload
            </text>
          </g>

          {/* Physical bins (distinct square outline + PHY tag) */}
          {simulation.physical_locations.map((loc) => {
            const summary = physMap.get(loc.bin_id);
            const detail = binDetails[loc.bin_id];
            const isOffline = !summary || summary.status === "offline";
            const risk = detail?.risk?.risk_level ?? "UNKNOWN";
            const prio = detail?.priority?.priority_level ?? "UNAVAILABLE";
            const fill = summary?.latest_fill_percent;
            const color = riskFillColor(risk, isOffline);
            const isSelected =
              selected?.kind === "physical" && selected.binId === loc.bin_id;

            return (
              <g
                key={loc.bin_id}
                transform={`translate(${loc.x}, ${loc.y})`}
                onClick={() => onSelect({ kind: "physical", binId: loc.bin_id })}
                style={{ cursor: "pointer" }}
              >
                {isSelected && (
                  <rect
                    x="-28"
                    y="-28"
                    width="56"
                    height="56"
                    rx="10"
                    fill="none"
                    stroke="#38bdf8"
                    strokeWidth="3"
                  />
                )}
                <rect
                  x="-21"
                  y="-21"
                  width="42"
                  height="42"
                  rx="7"
                  fill={color}
                  stroke="#ffffff"
                  strokeWidth="2.5"
                />
                <text
                  x="0"
                  y="-4"
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="10"
                  fontWeight="800"
                >
                  {loc.bin_id}
                </text>
                <text
                  x="0"
                  y="9"
                  textAnchor="middle"
                  fill="#f8fafc"
                  fontSize="9"
                  fontWeight="600"
                >
                  {fill !== null && fill !== undefined ? `${fill.toFixed(0)}%` : "N/A"}
                </text>
                <text
                  x="0"
                  y="33"
                  textAnchor="middle"
                  fill="#cbd5e1"
                  fontSize="9.5"
                  fontWeight="600"
                >
                  PHY • {isOffline ? "OFFLINE" : `${risk}/${prio}`}
                </text>
              </g>
            );
          })}

          {/* Simulated bins (distinct circle shape + SIM label) */}
          {simulation.simulated_bins.map((sb: SimulatedBinOut) => {
            const color = riskFillColor(sb.risk_level, false);
            const isSelected =
              selected?.kind === "simulated" && selected.binId === sb.bin_id;

            return (
              <g
                key={sb.bin_id}
                transform={`translate(${sb.x}, ${sb.y})`}
                onClick={() => onSelect({ kind: "simulated", binId: sb.bin_id })}
                style={{ cursor: "pointer" }}
              >
                {isSelected && (
                  <circle
                    cx="0"
                    cy="0"
                    r="27"
                    fill="none"
                    stroke="#38bdf8"
                    strokeWidth="3"
                  />
                )}
                <circle
                  cx="0"
                  cy="0"
                  r="20"
                  fill={color}
                  stroke="#cbd5e1"
                  strokeWidth="2"
                  strokeDasharray="4 2"
                />
                <text
                  x="0"
                  y="-3"
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="9.5"
                  fontWeight="700"
                >
                  {sb.bin_id}
                </text>
                <text
                  x="0"
                  y="9"
                  textAnchor="middle"
                  fill="#f8fafc"
                  fontSize="9"
                >
                  {sb.fill_percent.toFixed(0)}%
                </text>
                <text
                  x="0"
                  y="32"
                  textAnchor="middle"
                  fill="#94a3b8"
                  fontSize="9"
                >
                  SIM • {sb.risk_level}/{sb.priority_level}
                </text>
              </g>
            );
          })}

          {/* Simulated Trucks */}
          {simulation.trucks.map((truck) => {
            const badgeColor =
              truck.truck_id === "TRUCK_01" ? "#0284c7" : "#7c3aed";
            return (
              <g
                key={truck.truck_id}
                transform={`translate(${truck.x}, ${truck.y})`}
                style={{ transition: "transform 0.45s linear" }}
              >
                <rect
                  x="-19"
                  y="-13"
                  width="38"
                  height="26"
                  rx="5"
                  fill={badgeColor}
                  stroke="#f8fafc"
                  strokeWidth="2"
                />
                <text
                  x="0"
                  y="3"
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="9"
                  fontWeight="800"
                >
                  {truck.truck_id.replace("TRUCK_", "T")}
                </text>
                <text
                  x="0"
                  y="-18"
                  textAnchor="middle"
                  fill="#e2e8f0"
                  fontSize="9"
                  fontWeight="700"
                >
                  {truck.truck_id} ({truck.state})
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Map Legend */}
      <div className="legend-row">
        <span>
          <span className="legend-dot" style={{ background: "#16a34a" }} />
          LOW Risk
        </span>
        <span>
          <span className="legend-dot" style={{ background: "#d97706" }} />
          MEDIUM Risk
        </span>
        <span>
          <span className="legend-dot" style={{ background: "#dc2626" }} />
          HIGH Risk
        </span>
        <span>
          <span className="legend-dot" style={{ background: "#64748b" }} />
          Offline / UNKNOWN
        </span>
        <span>
          <strong>Square (Solid Border):</strong> Physical Bin (BIN_01–02)
        </span>
        <span>
          <strong>Circle (Dashed Border):</strong> Simulated Bin (SIM_01–08)
        </span>
        <span>
          <strong>T1 / T2:</strong> Simulated Trucks
        </span>
      </div>
    </div>
  );
}
