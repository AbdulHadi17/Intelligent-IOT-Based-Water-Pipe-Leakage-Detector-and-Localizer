from app.detection import Detection
from app.storage import WaterStore


def test_store_persists_readings_alerts_and_csv(tmp_path):
    store = WaterStore(tmp_path / "water.sqlite3")
    snapshot = {
        "S1": {"flow": 3.5, "pressure": 4.6, "available": True},
        "S2": {"flow": 0.0, "pressure": 0.0, "available": False},
    }
    detections = {
        "S1": Detection(True, 0.91, "leak", "flow and pressure mismatch", True),
        "S2": Detection(False, 0.0, "sensor_fault", "sensor disconnected"),
    }

    assert store.record_snapshot("Major leak on S1", snapshot, detections) == 2
    store.record_alert("Major leak on S1", "Critical leak", "close", "V_A")

    reopened_store = WaterStore(tmp_path / "water.sqlite3")
    readings = reopened_store.recent_readings()
    assert len(readings) == 2
    assert readings[0]["sensor_id"] == "S2"
    assert readings[0]["available"] == 0
    assert readings[1]["anomaly"] == 1
    assert reopened_store.recent_alerts()[0]["valve"] == "V_A"
    exported = reopened_store.readings_csv()
    assert "sensor_id" in exported
    assert "flow and pressure mismatch" in exported
