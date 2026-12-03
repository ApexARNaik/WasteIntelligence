interface BinFillGraphicProps {
  fillPercent: number | null | undefined;
  riskLevel?: string | null;
  isOffline?: boolean;
  isDisconnected?: boolean;
}

function fillColor(
  fill: number | null | undefined,
  risk?: string | null,
  offline?: boolean
): string {
  if (offline || fill === null || fill === undefined) return "#94a3b8";
  if (risk === "HIGH" || fill >= 80) return "#dc2626";
  if (risk === "MEDIUM" || fill >= 50) return "#d97706";
  return "#16a34a";
}

export function BinFillGraphic({
  fillPercent,
  riskLevel,
  isOffline,
  isDisconnected,
}: BinFillGraphicProps) {
  const hasVal = fillPercent !== null && fillPercent !== undefined;
  const clamped = hasVal ? Math.max(0, Math.min(100, fillPercent)) : 0;
  const maxBarH = 92;
  const barH = (clamped / 100) * maxBarH;
  const barY = 22 + (maxBarH - barH);
  const color = fillColor(fillPercent, riskLevel, isOffline || isDisconnected);

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
      <svg
        width="84"
        height="126"
        viewBox="0 0 84 126"
        aria-label="Graphical waste bin fill indicator"
      >
        {/* Handle & Lid */}
        <rect x="31" y="4" width="22" height="6" rx="3" fill="#475569" />
        <rect x="12" y="10" width="60" height="8" rx="4" fill="#334155" />
        {/* Bin Body */}
        <rect
          x="16"
          y="20"
          width="52"
          height="96"
          rx="7"
          fill="#f8fafc"
          stroke="#475569"
          strokeWidth="2.5"
        />
        {/* Dynamic Fill Bar */}
        {hasVal && (
          <rect
            x="19"
            y={barY}
            width="46"
            height={barH}
            rx="4"
            fill={color}
            opacity={isOffline || isDisconnected ? 0.45 : 0.9}
            style={{ transition: "height 0.4s ease, y 0.4s ease" }}
          />
        )}
        {/* Percentage Text */}
        <text
          x="42"
          y="72"
          textAnchor="middle"
          fontSize="13.5"
          fontWeight="800"
          fill="#0f172a"
        >
          {hasVal ? `${fillPercent.toFixed(0)}%` : "—"}
        </text>
      </svg>

      <div>
        <div style={{ fontSize: 30, fontWeight: 800, lineHeight: 1.1, letterSpacing: "-0.02em" }}>
          {hasVal ? `${fillPercent.toFixed(1)}%` : "No reading"}
        </div>
        <div style={{ fontSize: 12.5, color: "var(--text-muted)", marginTop: 4 }}>
          {isDisconnected
            ? "Connection lost (stale)"
            : isOffline
            ? "Offline (stale reading)"
            : hasVal
            ? "Live bin fill level"
            : "Sensor reported no reading"}
        </div>
      </div>
    </div>
  );
}
