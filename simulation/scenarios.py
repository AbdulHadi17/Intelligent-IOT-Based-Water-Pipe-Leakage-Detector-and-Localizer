from dataclasses import dataclass


@dataclass
class Scenario:
    name: str
    kind: str
    segment: str | None = None
    severity: str = "minor"
    duration: int = 20


SCENARIOS = [
    Scenario("Normal operation", "normal"),
    Scenario("Minor leak on S5", "leak", "S5", "minor"),
    Scenario("Major leak on S7", "leak", "S7", "major"),
    Scenario("Demand surge at B2", "demand"),
    Scenario("Sensor fault on S3", "sensor_fault", "S3"),
    Scenario("Disconnected pressure sensor", "disconnected", "S9"),
]
