import csv
import io
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class WaterStore:
    def __init__(self, database: str | Path | None = None):
        default_path = Path(__file__).resolve().parents[1] / "data" / "water_demo.sqlite3"
        self.database = Path(database or os.environ.get("WATER_DEMO_DB", default_path))
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS readings (
                    id INTEGER PRIMARY KEY,
                    recorded_at TEXT NOT NULL,
                    scenario TEXT NOT NULL,
                    sensor_id TEXT NOT NULL,
                    available INTEGER NOT NULL,
                    flow REAL,
                    pressure REAL,
                    anomaly INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    evidence TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS readings_recorded_at
                    ON readings(recorded_at);
                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY,
                    recorded_at TEXT NOT NULL,
                    scenario TEXT NOT NULL,
                    alert TEXT NOT NULL,
                    action TEXT NOT NULL,
                    valve TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS alerts_recorded_at
                    ON alerts(recorded_at);
                """
            )

    def record_snapshot(self, scenario: str, snapshot: dict, detections: dict) -> int:
        recorded_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        rows = [
            (
                recorded_at,
                scenario,
                sensor_id,
                int(reading.get("available", True)),
                reading.get("flow"),
                reading.get("pressure"),
                int(detections[sensor_id].anomaly),
                detections[sensor_id].kind,
                detections[sensor_id].confidence,
                detections[sensor_id].evidence,
            )
            for sensor_id, reading in snapshot.items()
        ]
        with sqlite3.connect(self.database) as connection:
            connection.executemany(
                """
                INSERT INTO readings (
                    recorded_at, scenario, sensor_id, available, flow, pressure,
                    anomaly, kind, confidence, evidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
        return len(rows)

    def record_alert(self, scenario: str, alert: str, action: str, valve: str) -> None:
        recorded_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        with sqlite3.connect(self.database) as connection:
            connection.execute(
                """
                INSERT INTO alerts (recorded_at, scenario, alert, action, valve)
                VALUES (?, ?, ?, ?, ?)
                """,
                (recorded_at, scenario, alert, action, valve),
            )

    def recent_readings(self, limit: int = 500) -> list[dict]:
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT recorded_at, scenario, sensor_id, available, flow, pressure,
                       anomaly, kind, confidence, evidence
                FROM readings
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def recent_alerts(self, limit: int = 100) -> list[dict]:
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT recorded_at, scenario, alert, action, valve
                FROM alerts
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def readings_csv(self, limit: int = 10000) -> str:
        rows = self.recent_readings(limit)
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=[
                "recorded_at", "scenario", "sensor_id", "available", "flow",
                "pressure", "anomaly", "kind", "confidence", "evidence",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
        return output.getvalue()
