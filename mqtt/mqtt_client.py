import json
import time
import threading
from typing import Dict
from collections import deque

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None


class MQTTDataGateway:
    def __init__(self, broker: str = "localhost", port: int = 1883, client_id: str = "water-demo"):
        self.broker = broker
        self.port = port
        self.connected = False
        self.running = False
        self.thread = None
        self.client = None
        self.readings = {}
        self._incoming = deque()
        self._lock = threading.Lock()
        self._pending_publish = {}
        self.publish_count = 0
        self.acknowledged_count = 0
        self.delivery_latency_ms = deque(maxlen=1000)
        self.connected_at = None
        self.last_error = None
        if mqtt:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
            self.client.on_connect = self._on_connect
            self.client.on_disconnect = self._on_disconnect
            self.client.on_message = self._on_message
            self.client.on_publish = self._on_publish

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        self.connected = reason_code == 0
        if self.connected:
            self.connected_at = time.monotonic()
            client.subscribe("water/sensors/+/reading", qos=1)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connected = False
        self.connected_at = None

    def _on_publish(self, client, userdata, message_id, reason_code, properties):
        with self._lock:
            sent_at = self._pending_publish.pop(message_id, None)
            if sent_at is not None and reason_code == 0:
                self.acknowledged_count += 1
                self.delivery_latency_ms.append((time.monotonic() - sent_at) * 1000)

    def _on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))
            sensor_id = payload["sensor_id"]
            reading = {
                "flow": float(payload["flow"]),
                "pressure": float(payload["pressure"]),
                "upstream_pressure": float(payload["upstream_pressure"]),
                "downstream_pressure": float(payload["downstream_pressure"]),
                "available": True,
                "timestamp": float(payload["timestamp"]),
            }
            with self._lock:
                self.readings[sensor_id] = reading
                self._incoming.append(sensor_id)
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            self.last_error = f"Invalid sensor message: {error}"

    def connect(self, timeout: float = 2.0) -> bool:
        if not self.client:
            self.last_error = "Paho MQTT is not installed."
            return False
        try:
            result = self.client.connect(self.broker, self.port, keepalive=30)
            if result != mqtt.MQTT_ERR_SUCCESS:
                self.last_error = f"MQTT connect returned code {result}."
                return False
            self.client.loop_start()
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and not self.connected:
                time.sleep(0.02)
            if not self.connected:
                self.last_error = f"No MQTT connection to {self.broker}:{self.port}."
                return False
            self.last_error = None
            return True
        except (OSError, ValueError) as error:
            self.last_error = f"MQTT connection failed: {error}"
            return False

    def publish(self, topic: str, payload: dict) -> bool:
        if not self.connected or not self.client:
            return False
        result = self.client.publish(topic, json.dumps(payload), qos=1)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            self.last_error = f"MQTT publish failed with code {result.rc}."
            return False
        with self._lock:
            self.publish_count += 1
            self._pending_publish[result.mid] = time.monotonic()
        return True

    def publish_readings(self, snapshot: Dict[str, dict]) -> int:
        published = 0
        timestamp = time.time()
        for sensor_id, reading in snapshot.items():
            if not reading.get("available", True):
                continue
            payload = {
                "sensor_id": sensor_id,
                "timestamp": timestamp,
                "flow": reading["flow"],
                "pressure": reading["pressure"],
                "upstream_pressure": reading["upstream_pressure"],
                "downstream_pressure": reading["downstream_pressure"],
            }
            published += int(self.publish(f"water/sensors/{sensor_id}/reading", payload))
        return published

    def drain_readings(self, sensor_ids: list[str], stale_after: float = 5.0) -> dict:
        now = time.time()
        with self._lock:
            latest = dict(self.readings)
            self._incoming.clear()
        result = {}
        for sensor_id in sensor_ids:
            reading = latest.get(sensor_id)
            if reading and now - reading["timestamp"] <= stale_after:
                result[sensor_id] = dict(reading, available=True)
            elif reading:
                result[sensor_id] = dict(reading, available=False)
            else:
                result[sensor_id] = {
                    "flow": 0.0,
                    "pressure": 0.0,
                    "upstream_pressure": 0.0,
                    "downstream_pressure": 0.0,
                    "available": False,
                }
        return result

    def stop(self) -> None:
        if self.client:
            if self.connected:
                self.client.disconnect()
            self.client.loop_stop()
        self.connected = False
