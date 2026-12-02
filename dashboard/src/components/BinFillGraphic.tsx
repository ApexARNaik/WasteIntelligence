interface BinFillGraphicProps {
  fillPercent: number | null | undefined;
  riskLevel?: string | null;
  isOffline?: boolean;
}

function fillColor(fill: number | null | undefined, risk?: string | null): string {
  if (fill === null || fill === undefined) return "#94a3b8";
  if (risk === "HIGH" || fill >= 80) return "#dc2626";
  if (risk === "MEDIUM" || fill >= 50) return "#d97706";
  return "#16a34a";
}

export function BinFillGraphic({
  fillPercent,
  riskLevel,
  isOffline,
}: BinFillGraphicProps) {
  const hasVal = fillPercent !== null && fillPercent !== undefined;
  const clamped = hasVal ? Math.max(0, Math.min(100, fillPercent)) : 0;
  const maxBarH = 72;
  const barH = (clamped / 100) * maxBarH;
  const barY = 20 + (maxBarH - barH);
  const color = fillColor(fillPercent, riskLevel);

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
      <svg width="76" height="106" viewBox="0 0 76 106" aria-label="Bin fill indicator">
        {/* Lid */}
        <rect x="12" y="8" width="52" height="7" rx="3" fill="#334155" />
        <rect x="29" y="3" width="18" height="5" rx="2" fill="#475569" />
        {/* Body */}
        <rect
          x="16"
          y="18"
          width="44"
          height="78"
          rx="5"
          fill="#f1f5f9"
          stroke="#475569"
          strokeWidth="2.5"
        />
        {/* Fill level bar */}
        {hasVal && (
          <rect
            x="19"
            y={barY}
            width="38"
            height={barH}
            rx="3"
            fill={color}
            opacity={isOffline ? 0.45 : 0.9}
          />
        )}
        {/* Label inside bin */}
        <text
          x="38"
          y="61"
          textAnchor="middle"
          fontSize="12"
          fontWeight="700"
          fill="#0f172a"
        >
          {hasVal ? `${fillPercent.toFixed(0)}%` : "NULL"}
        </text>
      </svg>
      <div>
        <div style={{ fontSize: 22, fontWeight: 700 }}>
          {hasVal ? `${fillPercent.toFixed(1)}%` : "Unavailable (null)"}
        </div>
        <div style={{ fontSize: 12, color: "#64748b" }}>
          {isOffline
            ? "Stale reading (bin offline)"
            : hasVal
            ? "Measured ultrasonic fill"
            : "Sensor reported null (not 0%)"}
        </div>
      </div>
    </div>
  );
}
