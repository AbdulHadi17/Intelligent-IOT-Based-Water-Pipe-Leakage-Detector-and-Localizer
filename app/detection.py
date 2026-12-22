from dataclasses import dataclass
from typing import Dict
import numpy as np


@dataclass
class Detection:
    anomaly: bool
    confidence: float
    kind: str
    evidence: str
    critical: bool = False


class DetectionEngine:
    def __init__(self):
        self.isolation = None
        self.random_forest = None
        self.model_trained = False
        self._fallback_leak_center = np.array([13.8, 4.1, 1.0, -0.35, 6.0])
        self._fallback_normal_center = np.array([12.0, 4.8, 0.0, 0.0, 6.0])
        self._fallback_fault_center = np.array([1.0, 6.8, 0.0, 0.0, 6.0])

    def train(self, frame) -> None:
        features = np.asarray([
            [row["flow"], row["pressure"], row["flow_delta"], row["pressure_delta"], row["demand"]]
            for row in frame
        ])
        labels = np.asarray([row["label"] for row in frame])
        try:
            from sklearn.ensemble import IsolationForest, RandomForestClassifier
            self.isolation = IsolationForest(n_estimators=100, contamination=0.12, random_state=42)
            self.random_forest = RandomForestClassifier(n_estimators=150, random_state=42)
            self.isolation.fit(features)
            self.random_forest.fit(features, labels)
        except (ImportError, OSError):
            leak = features[labels == 1]
            normal = features[labels == 0]
            if len(leak):
                self._fallback_leak_center = leak.mean(axis=0)
            if len(normal):
                self._fallback_normal_center = normal.mean(axis=0)
            fault = features[labels == 2]
            if len(fault):
                self._fallback_fault_center = fault.mean(axis=0)
        self.model_trained = True

    def generate_synthetic_training_data(self, samples: int = 3000, seed: int = 42) -> list:
        rng = np.random.default_rng(seed)
        demand = rng.normal(6.0, 1.2, samples)
        flow = demand + rng.normal(0.0, 0.25, samples)
        pressure = 5.2 - flow / 25.0 + rng.normal(0.0, 0.08, samples)
        flow_delta = rng.normal(0.0, 0.6, samples)
        pressure_delta = rng.normal(0.0, 0.15, samples)
        labels = np.zeros(samples)
        scenarios = np.full(samples, "normal", dtype=object)

        leak_mask = rng.random(samples) < 0.38
        flow[leak_mask] += rng.normal(1.8, 0.45, leak_mask.sum())
        pressure[leak_mask] -= rng.normal(0.8, 0.18, leak_mask.sum())
        flow_delta[leak_mask] += rng.normal(1.0, 0.5, leak_mask.sum())
        pressure_delta[leak_mask] -= rng.normal(0.35, 0.15, leak_mask.sum())
        labels[leak_mask] = 1
        scenarios[leak_mask] = "leak"

        surge_mask = (~leak_mask) & (rng.random(samples) < 0.18)
        surge = rng.normal(2.0, 0.5, surge_mask.sum())
        demand[surge_mask] += surge
        flow[surge_mask] += surge
        pressure[surge_mask] -= surge / 25.0
        scenarios[surge_mask] = "demand_surge"

        fault_mask = (~leak_mask) & (rng.random(samples) < 0.08)
        pressure[fault_mask] += rng.normal(2.0, 0.5, fault_mask.sum())
        flow[fault_mask] *= rng.normal(0.1, 0.05, fault_mask.sum())
        labels[fault_mask] = 2
        scenarios[fault_mask] = "sensor_fault"

        return [
            {
                "flow": float(flow[index]),
                "pressure": float(pressure[index]),
                "flow_delta": float(flow_delta[index]),
                "pressure_delta": float(pressure_delta[index]),
                "demand": float(demand[index]),
                "label": int(labels[index]),
                "scenario": str(scenarios[index]),
            }
            for index in range(samples)
        ]

    def train_default(self) -> None:
        self.train(self.generate_synthetic_training_data())

    def predict_leak(self, row: dict) -> bool:
        if not self.model_trained:
            self.train_default()
        features = np.array([[
            row["flow"], row["pressure"], row["flow_delta"],
            row["pressure_delta"], row["demand"],
        ]])
        if self.random_forest is not None:
            probabilities = self.random_forest.predict_proba(features)[0]
            classes = list(self.random_forest.classes_)
            leak_probability = float(probabilities[classes.index(1)]) if 1 in classes else 0.0
            return leak_probability >= 0.40
        expected_flow = row["demand"]
        expected_pressure = 5.2 - expected_flow / 25.0
        excess_flow = row["flow"] - expected_flow
        pressure_deficit = expected_pressure - row["pressure"]
        return excess_flow > 0.2 and pressure_deficit > 0.15

    def analyze(
        self,
        snapshot: Dict[str, Dict[str, float]],
        previous: Dict[str, Dict[str, float]] | None,
        demand: float,
        expected: Dict[str, Dict[str, float]] | None = None,
    ) -> Dict[str, Detection]:
        if not self.model_trained:
            self.train_default()
        results = {}
        for segment, reading in snapshot.items():
            if not reading.get("available", True):
                results[segment] = Detection(
                    False, 0.0, "sensor_fault", "sensor disconnected or stale",
                )
                continue
            flow_delta = 0.0
            pressure_delta = 0.0
            if previous and segment in previous:
                flow_delta = reading["flow"] - previous[segment]["flow"]
                pressure_delta = reading["pressure"] - previous[segment]["pressure"]
            expected_flow = expected[segment]["flow"] if expected and segment in expected else None
            expected_pressure = expected[segment]["pressure"] if expected and segment in expected else None

            model_demand = expected_flow if expected_flow is not None else demand
            features = np.array([[
                reading["flow"], reading["pressure"], flow_delta, pressure_delta, model_demand,
            ]])
            fault_probability = 0.0
            if self.isolation is not None and self.random_forest is not None:
                iso_score = -float(self.isolation.score_samples(features)[0])
                probabilities = self.random_forest.predict_proba(features)[0]
                classes = list(self.random_forest.classes_)
                ml_probability = float(probabilities[classes.index(1)]) if 1 in classes else 0.0
                fault_probability = float(probabilities[classes.index(2)]) if 2 in classes else 0.0
            else:
                values = features[0]
                scales = np.array([2.0, 0.8, 1.0, 0.5, 1.5])
                leak_distance = float((np.abs(values - self._fallback_leak_center) / scales).sum())
                normal_distance = float((np.abs(values - self._fallback_normal_center) / scales).sum())
                fault_distance = float((np.abs(values - self._fallback_fault_center) / scales).sum())
                nearest = min(leak_distance, normal_distance, fault_distance)
                ml_probability = 1.0 if leak_distance == nearest else 0.25
                fault_probability = 0.9 if fault_distance == nearest else 0.0
                iso_score = min(1.0, max(0.0, (leak_distance - normal_distance + 8.0) / 16.0))

            flow_excess = (
                reading["flow"] - expected_flow if expected_flow is not None else 0.0
            )
            pressure_deficit_amount = (
                expected_pressure - reading["pressure"] if expected_pressure is not None else 0.0
            )
            if expected and segment in expected and "upstream_pressure" in reading:
                expected_reading = expected[segment]
                upstream_error = expected_reading["upstream_pressure"] - reading["upstream_pressure"]
                downstream_error = expected_reading["downstream_pressure"] - reading["downstream_pressure"]
                pressure_deficit_amount = max(
                    pressure_deficit_amount,
                    downstream_error - upstream_error,
                )
            excess_flow = expected_flow is not None and flow_excess > 0.5
            pressure_deficit = expected_pressure is not None and pressure_deficit_amount > 0.1
            flow_imbalance = max(0.0, flow_delta) > 0.8 or excess_flow
            pressure_drop = pressure_delta < -0.25 or pressure_deficit
            low_pressure = reading["pressure"] < 3.8
            sensor_signature = (
                expected_flow is not None
                and expected_pressure is not None
                and reading["flow"] < expected_flow * 0.35
                and reading["pressure"] > expected_pressure + 0.7
            )
            model_sensor_fault = (
                expected_flow is not None
                and expected_pressure is not None
                and fault_probability >= 0.75
                and reading["flow"] < expected_flow * 0.6
                and reading["pressure"] > expected_pressure + 0.4
            )
            sensor_bad = (
                sensor_signature or model_sensor_fault
            )

            evidence_parts = []
            if flow_imbalance:
                evidence_parts.append("flow above expected" if excess_flow else "flow imbalance")
            if pressure_drop:
                evidence_parts.append("pressure below expected" if pressure_deficit else "pressure drop")
            if low_pressure:
                evidence_parts.append("low pressure")
            if sensor_bad:
                evidence_parts.append("sensor fault")

            rule_score = sum((flow_imbalance, pressure_drop, low_pressure))
            confidence = min(0.99, 0.45 * rule_score + 0.30 * ml_probability + 0.10 * iso_score)
            model_confirmation = (
                flow_excess > 0.6
                and pressure_deficit_amount > 0.2
                and ml_probability > 0.65
            )
            has_expected_baseline = expected_flow is not None and expected_pressure is not None
            residual_confirmation = has_expected_baseline and excess_flow and pressure_deficit
            temporal_confirmation = (
                not has_expected_baseline and flow_delta > 0.8 and pressure_delta < -0.25
            )
            anomaly = not sensor_bad and (
                residual_confirmation or temporal_confirmation or model_confirmation
            )
            critical = anomaly and flow_excess > 1.5 and pressure_deficit_amount > 0.35

            kind = "leak" if anomaly else "sensor_fault" if sensor_bad else "normal"
            evidence = ", ".join(evidence_parts) if evidence_parts else "stable readings"
            results[segment] = Detection(anomaly, round(confidence, 3), kind, evidence, critical)
        return results

