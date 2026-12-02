"""SQLAlchemy ORM models for bins and telemetry records."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    TypeDecorator,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class UTCDateTime(TypeDecorator):
    """Store datetimes in UTC and always return timezone-aware UTC datetimes."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Bin(Base):
    """Registered waste bin metadata and latest communication state."""

    __tablename__ = "bins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    location: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_physical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mq_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mq_type_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    empty_distance_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    full_distance_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True, index=True
    )
    last_transport: Mapped[str | None] = mapped_column(String(16), nullable=True)
    latest_telemetry_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "telemetry.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_bins_latest_telemetry_id",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    latest_telemetry: Mapped["Telemetry | None"] = relationship(
        "Telemetry",
        foreign_keys=[latest_telemetry_id],
        post_update=True,
        lazy="joined",
    )
    telemetry_records: Mapped[list["Telemetry"]] = relationship(
        "Telemetry",
        back_populates="bin",
        foreign_keys="Telemetry.bin_id",
        primaryjoin="Bin.bin_id == Telemetry.bin_id",
    )


class Telemetry(Base):
    """Historical sensor telemetry record."""

    __tablename__ = "telemetry"
    __table_args__ = (
        Index("ix_telemetry_bin_id_ingested_at", "bin_id", "ingested_at"),
        Index("ix_telemetry_bin_id_received_at", "bin_id", "received_at"),
        Index(
            "ix_telemetry_bin_id_payload_hash_ingested_at",
            "bin_id",
            "payload_hash",
            "ingested_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("bins.bin_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    packet_id: Mapped[int] = mapped_column(Integer, nullable=False)
    uptime_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    fill_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    mq_type: Mapped[str] = mapped_column(String(32), nullable=False)
    gas_raw: Mapped[int] = mapped_column(Integer, nullable=False)
    transport: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    gateway_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gateway_packet_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rssi_dbm: Mapped[float | None] = mapped_column(Float, nullable=True)
    snr_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, index=True
    )
    ingested_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        index=True,
        default=lambda: datetime.now(timezone.utc),
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    data_provenance: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown", index=True
    )
    mq_type_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    calibration_applied: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    calibration_mq_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    calibration_baseline_adc: Mapped[float | None] = mapped_column(Float, nullable=True)
    gas_relative_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    bin: Mapped["Bin"] = relationship(
        "Bin",
        back_populates="telemetry_records",
        foreign_keys=[bin_id],
        primaryjoin="Telemetry.bin_id == Bin.bin_id",
    )


class BinCalibration(Base):
    """Per-bin sensor calibration and MQ type confirmation configuration."""

    __tablename__ = "bin_calibrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("bins.bin_id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    mq_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mq_type_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    baseline_adc: Mapped[float | None] = mapped_column(Float, nullable=True)
    direction: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    empty_distance_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    full_distance_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    calibrated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class Alert(Base):
    """Persistent rule-based alert record with active/resolved lifecycle."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_bin_type_status", "bin_id", "alert_type", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("bins.bin_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        index=True,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SimulatedBin(Base):
    """Isolated simulated bin state for digital twin and collection simulation."""

    __tablename__ = "simulated_bins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    sector: Mapped[str] = mapped_column(String(128), nullable=False)
    node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    x: Mapped[float] = mapped_column(Float, nullable=False)
    y: Mapped[float] = mapped_column(Float, nullable=False)
    fill_percent: Mapped[float] = mapped_column(Float, nullable=False)
    gas_relative_percent: Mapped[float] = mapped_column(Float, nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    humidity: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW")
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    priority_level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW")
    simulation_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active"
    )
    last_collection_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class SimulatedAlert(Base):
    """Rule-based alerts generated exclusively for simulated bins."""

    __tablename__ = "simulated_alerts"
    __table_args__ = (
        Index("ix_sim_alerts_bin_type_status", "bin_id", "alert_type", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        index=True,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SimulatedTruck(Base):
    """Simulated waste collection truck state along virtual road graph."""

    __tablename__ = "simulated_trucks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    truck_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    x: Mapped[float] = mapped_column(Float, nullable=False)
    y: Mapped[float] = mapped_column(Float, nullable=False)
    current_node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    capacity: Mapped[float] = mapped_column(Float, nullable=False, default=200.0)
    current_load: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="IDLE")
    assigned_bin_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_event_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    route_json: Mapped[str] = mapped_column(String(4096), nullable=False, default="[]")
    route_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    segment_progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    collection_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class CollectionEvent(Base):
    """Audit trail of simulated truck collection missions (physical or simulated)."""

    __tablename__ = "collection_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bin_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    truck_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    bin_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    dispatch_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    arrival_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completion_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    fill_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    fill_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    completion_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
