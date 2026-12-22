import json
import time
from types import SimpleNamespace

from mqtt.mqtt_client import MQTTDataGateway


def test_drain_readings_marks_missing_sensor_unavailable():
    gateway = MQTTDataGateway()
    readings = gateway.drain_readings(["S1"])
    assert readings["S1"]["available"] is False


def test_drain_readings_returns_fresh_sensor_payload():
    gateway = MQTTDataGateway()
    gateway.readings["S1"] = {
        "flow": 3.0,
        "pressure": 4.5,
        "upstream_pressure": 4.8,
        "downstream_pressure": 4.2,
        "timestamp": time.time(),
    }
    assert gateway.drain_readings(["S1"])["S1"]["available"] is True


def test_drain_readings_marks_stale_sensor_unavailable():
    gateway = MQTTDataGateway()
    gateway.readings["S1"] = {
        "flow": 3.0,
        "pressure": 4.5,
        "upstream_pressure": 4.8,
        "downstream_pressure": 4.2,
        "timestamp": time.time() - 10,
    }
    assert gateway.drain_readings(["S1"], stale_after=2)["S1"]["available"] is False


def test_mqtt_message_callback_accepts_sensor_telemetry():
    gateway = MQTTDataGateway()
    message = SimpleNamespace(
        payload=json.dumps({
            "sensor_id": "S4",
            "timestamp": time.time(),
            "flow": 2.5,
            "pressure": 4.6,
            "upstream_pressure": 4.7,
            "downstream_pressure": 4.5,
        }).encode("utf-8")
    )
    gateway._on_message(None, None, message)
    reading = gateway.drain_readings(["S4"])["S4"]
    assert reading["available"]
    assert reading["flow"] == 2.5
