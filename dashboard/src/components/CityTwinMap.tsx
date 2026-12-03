import type {
  BinDetailResponse,
  BinSummary,
  SimulatedBinOut,
  SimulationStateOut,
} from "../types/api";
import { formatPriorityLabel, formatRiskLabel, formatTruckState } from "../utils/format";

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

function riskColor(risk: string | null | undefined, offline = false): string {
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
          aria-label="Illustrative smart-city digital twin map"
        >
          <rect x="0" y="0" width="1000" height="600" fill="#0f172a" rx="8" />

          {/* Subtle City Blocks & Sector Labels */}
          <g fill="#162033" stroke="#24324a" strokeWidth="1.2">
            <rect x="35" y="45" width="160" height="515" rx="10" />
            <rect x="215" y="45" width="215" height="235" rx="10" />
            <rect x="215" y="340" width="215" height="220" rx="10" />
            <rect x="445" y="45" width="215" height="235" rx="10" />
            <rect x="445" y="340" width="215" height="220" rx="10" />
            <rect x="675" y="45" width="290" height="515" rx="10" />
          </g>
          <g fill="#475569" fontSize="10" fontWeight="700" letterSpacing="1">
            <text x="52" y="66">MUNICIPAL DEPOT ZONE</text>
            <text x="230" y="66">SECTOR A / B NORTH</text>
            <text x="230" y="548">SECTOR B SOUTH</text>
            <text x="460" y="66">SECTOR C CENTRAL</text>
            <text x="460" y="548">SECTOR C RIVER</text>
            <text x="692" y="66">SECTOR D / E EAST</text>
          </g>

          <text x="20" y="25" fill="#94a3b8" fontSize="11.5" fontWeight="600">
            ILLUSTRATIVE DIGITAL TWIN (VIRTUAL CITY COORDINATES — NOT A REAL GEOGRAPHIC MAP)
          </text>

          {/* Road Network */}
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
                  strokeWidth="14"
                  strokeLinecap="round"
                />
                <line
                  x1={u.x}
                  y1={u.y}
                  x2={v.x}
                  y2={v.y}
                  stroke="#64748b"
                  strokeWidth="1.5"
                  strokeDasharray="7 7"
                  opacity="0.7"
                />
              </g>
            );
          })}

          {/* Active Truck Routes */}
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
                strokeWidth="4"
                strokeDasharray="8 5"
                opacity="0.95"
              />
            );
          })}

          {/* Intersection Nodes */}
          {simulation.road_nodes.map((node) => (
            <circle key={node.node_id} cx={node.x} cy={node.y} r={4} fill="#94a3b8" />
          ))}

          {/* Depot Building Icon */}
          <g transform={`translate(${simulation.depot.x}, ${simulation.depot.y})`}>
            <polygon
              points="-28,-8 0,-26 28,-8"
              fill="#2563eb"
              stroke="#93c5fd"
              strokeWidth="1.8"
            />
            <rect
              x="-24"
              y="-8"
              width="48"
              height="30"
              rx="3"
              fill="#1e40af"
              stroke="#93c5fd"
              strokeWidth="1.8"
            />
            <rect x="-8" y="4" width="16" height="18" rx="2" fill="#0f172a" />
            <text x="0" y="36" textAnchor="middle" fill="#93c5fd" fontSize="10" fontWeight="700">
              DEPOT
            </text>
          </g>

          {/* Physical Bins (Square Frame + Recognizable Bin Icon) */}
          {simulation.physical_locations.map((loc) => {
            const summary = physMap.get(loc.bin_id);
            const detail = binDetails[loc.bin_id];
            const isOffline = !summary || summary.status === "offline";
            const risk = detail?.risk?.risk_level ?? "UNKNOWN";
            const prio = detail?.priority?.priority_level ?? "UNAVAILABLE";
            const fill = summary?.latest_fill_percent;
            const color = riskColor(risk, isOffline);
            const isSelected =
              selected?.kind === "physical" && selected.binId === loc.bin_id;
            const barH = fill !== null && fill !== undefined ? Math.max(2, (fill / 100) * 18) : 0;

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
                  x="-22"
                  y="-22"
                  width="44"
                  height="44"
                  rx="8"
                  fill="#0f172a"
                  stroke="#ffffff"
                  strokeWidth="2.5"
                />
                {/* Mini Bin Icon */}
                <rect x="-10" y="-14" width="20" height="3" rx="1.5" fill="#cbd5e1" />
                <rect
                  x="-9"
                  y="-10"
                  width="18"
                  height="22"
                  rx="2.5"
                  fill="#1e293b"
                  stroke={color}
                  strokeWidth="2"
                />
                {barH > 0 && (
                  <rect
                    x="-7"
                    y={10 - barH}
                    width="14"
                    height={barH}
                    rx="1"
                    fill={color}
                  />
                )}
                <text
                  x="0"
                  y="33"
                  textAnchor="middle"
                  fill="#f8fafc"
                  fontSize="9.5"
                  fontWeight="800"
                >
                  {loc.bin_id} (PHY)
                </text>
                <text x="0" y="44" textAnchor="middle" fill="#cbd5e1" fontSize="8.5">
                  {isOffline
                    ? "Offline"
                    : `${fill !== null && fill !== undefined ? `${fill.toFixed(0)}%` : "No reading"} • ${formatRiskLabel(risk)} / ${formatPriorityLabel(prio)}`}
                </text>
              </g>
            );
          })}

          {/* Simulated Bins (Dashed Circle + Mini Bin Icon) */}
          {simulation.simulated_bins.map((sb: SimulatedBinOut) => {
            const color = riskColor(sb.risk_level, false);
            const isSelected =
              selected?.kind === "simulated" && selected.binId === sb.bin_id;
            const barH = Math.max(2, (sb.fill_percent / 100) * 16);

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
                  r="21"
                  fill="#1e293b"
                  stroke={color}
                  strokeWidth="2.5"
                  strokeDasharray="4 2"
                />
                {/* Mini Bin Icon */}
                <rect x="-8" y="-12" width="16" height="2.5" rx="1" fill="#94a3b8" />
                <rect
                  x="-7"
                  y="-9"
                  width="14"
                  height="18"
                  rx="2"
                  fill="#0f172a"
                  stroke="#94a3b8"
                  strokeWidth="1.2"
                />
                <rect x="-5.5" y={7.5 - barH} width="11" height={barH} rx="1" fill={color} />
                <text x="0" y="31" textAnchor="middle" fill="#e2e8f0" fontSize="9" fontWeight="700">
                  {sb.bin_id} ({sb.fill_percent.toFixed(0)}%)
                </text>
                <text x="0" y="41" textAnchor="middle" fill="#94a3b8" fontSize="8">
                  SIM • {formatRiskLabel(sb.risk_level)}
                </text>
              </g>
            );
          })}

          {/* Recognizable Truck Icons */}
          {simulation.trucks.map((truck) => {
            const accent = truck.truck_id === "TRUCK_01" ? "#0284c7" : "#7c3aed";
            return (
              <g
                key={truck.truck_id}
                transform={`translate(${truck.x}, ${truck.y})`}
                style={{ transition: "transform 0.45s linear" }}
              >
                {/* Cargo box */}
                <rect
                  x="-20"
                  y="-12"
                  width="24"
                  height="16"
                  rx="2.5"
                  fill={accent}
                  stroke="#ffffff"
                  strokeWidth="1.5"
                />
                {/* Cab */}
                <path
                  d="M4,-10 L15,-10 L19,-3 L19,4 L4,4 Z"
                  fill="#38bdf8"
                  stroke="#ffffff"
                  strokeWidth="1.5"
                />
                {/* Wheels */}
                <circle cx="-12" cy="6" r="4" fill="#0f172a" stroke="#e2e8f0" strokeWidth="1.5" />
                <circle cx="11" cy="6" r="4" fill="#0f172a" stroke="#e2e8f0" strokeWidth="1.5" />
                <text
                  x="0"
                  y="-17"
                  textAnchor="middle"
                  fill="#f8fafc"
                  fontSize="9"
                  fontWeight="800"
                >
                  {truck.truck_id} • {formatTruckState(truck.state)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Compact Legend */}
      <div className="legend-row">
        <span>
          <span className="legend-dot" style={{ background: "#16a34a" }} />
          Low Risk
        </span>
        <span>
          <span className="legend-dot" style={{ background: "#d97706" }} />
          Medium Risk
        </span>
        <span>
          <span className="legend-dot" style={{ background: "#dc2626" }} />
          High Risk
        </span>
        <span>
          <span className="legend-dot" style={{ background: "#64748b" }} />
          Offline / Unknown
        </span>
        <span>
          <strong>Solid Square:</strong> Physical Bin (BIN_01–02)
        </span>
        <span>
          <strong>Dashed Circle:</strong> Simulated Bin (SIM_01–08)
        </span>
      </div>
    </div>
  );
}
