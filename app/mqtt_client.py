"""Paho MQTT 2.x background client for non-blocking telemetry ingestion."""

import logging
import threading

import paho.mqtt.client as mqtt
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.services.ingestion import ingest_raw_message

logger = logging.getLogger(__name__)


class TelemetryMQTTClient:
    """Manages the Paho MQTT 2.x connection lifecycle and message callbacks."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._connected = False
        self._lock = threading.Lock()
        self._client: mqtt.Client | None = None

    @property
    def is_connected(self) -> bool:
        """Return whether the MQTT client currently holds an active broker connection."""
        with self._lock:
            return self._connected

    def start(self) -> None:
        """Start the MQTT client in a background thread without blocking startup."""
        if not self._settings.mqtt_enabled:
            logger.info("MQTT client disabled by configuration")
            return

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self._settings.mqtt_client_id,
            protocol=mqtt.MQTTv311,
        )
        client.reconnect_delay_set(
            min_delay=self._settings.mqtt_reconnect_min_delay,
            max_delay=self._settings.mqtt_reconnect_max_delay,
        )
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message

        try:
            client.connect_async(
                self._settings.mqtt_host,
                self._settings.mqtt_port,
                keepalive=self._settings.mqtt_keepalive_seconds,
            )
            client.loop_start()
            self._client = client
            logger.info(
                "MQTT client started (broker=%s:%s, topic=%s)",
                self._settings.mqtt_host,
                self._settings.mqtt_port,
                self._settings.mqtt_topic,
            )
        except Exception as exc:
            logger.warning(
                "MQTT client failed to start (nonfatal; continuing in degraded mode): %s",
                exc,
            )

    def stop(self) -> None:
        """Disconnect and stop the MQTT background network loop cleanly."""
        client = self._client
        self._client = None
        with self._lock:
            self._connected = False
        if client is None:
            return
        try:
            client.disconnect()
        except Exception as exc:
            logger.debug("Ignoring error during MQTT disconnect: %s", exc)
        try:
            client.loop_stop()
        except Exception as exc:
            logger.debug("Ignoring error during MQTT loop_stop: %s", exc)
        logger.info("MQTT client stopped")

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            with self._lock:
                self._connected = False
            logger.warning("MQTT connection failed: reason_code=%s", reason_code)
            return

        with self._lock:
            self._connected = True

        result, mid = client.subscribe(self._settings.mqtt_topic, qos=1)
        if result == mqtt.MQTT_ERR_SUCCESS:
            logger.info(
                "MQTT connected and subscribed to %s (mid=%s)",
                self._settings.mqtt_topic,
                mid,
            )
        else:
            logger.warning(
                "MQTT connected but failed to subscribe to %s (rc=%s)",
                self._settings.mqtt_topic,
                result,
            )

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        with self._lock:
            self._connected = False
        if reason_code.is_failure:
            logger.warning("MQTT disconnected unexpectedly: reason_code=%s", reason_code)
        else:
            logger.info("MQTT disconnected cleanly")

    def _on_message(self, client, userdata, msg: mqtt.MQTTMessage) -> None:
        try:
            ingest_raw_message(
                raw_payload=msg.payload,
                session_factory=self._session_factory,
                settings=self._settings,
            )
        except Exception as exc:
            logger.exception("Unhandled error in MQTT on_message callback: %s", exc)
