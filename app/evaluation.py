import json
import time

import numpy as np
from app.control import decide_action
from app.detection import DetectionEngine
from app.localization import localize
from simulation.network import WaterNetwork


def evaluate_predictions(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    false_alarm = fp / (fp + tn) if fp + tn else 0.0
    return {
        "precision": round(float(precision), 3),
        "recall": round(float(recall), 3),
        "f1": round(float(f1), 3),
        "false_alarm_rate": round(false_alarm, 3),
    }


def evaluate_holdout(samples: int = 1200) -> dict:
    engine = DetectionEngine()
    training = engine.generate_synthetic_training_data(samples, seed=1401)
    test = engine.generate_synthetic_training_data(samples, seed=9817)
    engine.train(training)

    truth = [int(row["label"] == 1) for row in test]
    hybrid_predictions = []
    for row in test:
        expected_flow = row["demand"]
        expected_pressure = 5.2 - expected_flow / 25.0
        snapshot = {"S1": {"flow": row["flow"], "pressure": row["pressure"]}}
        previous = {
            "S1": {
                "flow": row["flow"] - row["flow_delta"],
                "pressure": row["pressure"] - row["pressure_delta"],
            }
        }
        detection = engine.analyze(
            snapshot,
            previous,
            demand=row["demand"],
            expected={"S1": {"flow": expected_flow, "pressure": expected_pressure}},
        )["S1"]
        hybrid_predictions.append(int(detection.anomaly and detection.kind == "leak"))
    rule_predictions = [
        int(
            row["flow_delta"] > 0.8
            and row["pressure_delta"] < -0.25
        )
        for row in test
    ]
    demand_rows = [
        index for index, row in enumerate(test)
        if row["scenario"] == "demand_surge"
    ]
    surge_false_alarm = (
        sum(hybrid_predictions[index] for index in demand_rows) / len(demand_rows)
        if demand_rows else 0.0
    )
    return {
        "hybrid": evaluate_predictions(truth, hybrid_predictions),
        "rule_baseline": evaluate_predictions(truth, rule_predictions),
        "demand_surge_false_alarm_rate": round(float(surge_false_alarm), 3),
    }


def evaluate_network_scenarios(leak_trials: int = 30) -> dict:
    engine = DetectionEngine()
    engine.train_default()
    localized = 0
    valve_success = 0
    latency_ms = []

    for trial in range(leak_trials):
        network = WaterNetwork(seed=trial + 300)
        segment = network.segments[trial % len(network.segments)]
        severity = "major" if trial % 2 == 0 else "minor"
        network.inject_leak(segment, severity)
        expected = network.expected_snapshot()
        snapshot = network.snapshot(noise=0.03)
        started = time.perf_counter()
        detections = engine.analyze(
            snapshot,
            None,
            demand=sum(network.demand.values()),
            expected=expected,
        )
        latency_ms.append((time.perf_counter() - started) * 1000)
        ranked = localize(snapshot, None, detections, graph=network.graph, expected=expected)
        if ranked and ranked[0]["segment"] == segment:
            localized += 1
        action = decide_action(ranked, network)
        if (
            severity == "major"
            and action
            and network.is_segment_isolated(segment)
            and network.segment_flow(segment) == 0
        ):
            valve_success += 1

    surge_network = WaterNetwork(seed=700)
    surge_network.set_demand({"B2": 4.5})
    surge_expected = surge_network.expected_snapshot()
    surge_snapshot = surge_network.snapshot(noise=0.03)
    surge_detections = engine.analyze(
        surge_snapshot,
        None,
        demand=sum(surge_network.demand.values()),
        expected=surge_expected,
    )
    surge_flagged = any(item.anomaly for item in surge_detections.values())

    fault_network = WaterNetwork(seed=701)
    fault_expected = fault_network.expected_snapshot()
    fault_snapshot = fault_network.snapshot(noise=0.03, sensor_fault="S3")
    fault_detections = engine.analyze(
        fault_snapshot,
        None,
        demand=sum(fault_network.demand.values()),
        expected=fault_expected,
    )
    fault_detected = fault_detections["S3"].kind == "sensor_fault"

    return {
        "localization_accuracy": round(localized / leak_trials, 3) if leak_trials else 0.0,
        "valve_response_success_rate": round(
            valve_success / ((leak_trials + 1) // 2), 3
        ) if leak_trials else 0.0,
        "mean_detection_latency_ms": round(float(np.mean(latency_ms)), 3) if latency_ms else 0.0,
        "demand_surge_flagged_as_leak": surge_flagged,
        "sensor_fault_detected": fault_detected,
        "leak_trials": leak_trials,
    }


def benchmark_modes(iterations: int = 100) -> list:
    rows = []
    logical_delay_ms = {"edge": 0.0, "fog": 5.0, "cloud": 25.0}
    payload = [
        {
            "sensor_id": f"S{index}",
            "timestamp": 1_700_000_000.0,
            "flow": 10.0 + index,
            "pressure": 4.8,
            "upstream_pressure": 4.9,
            "downstream_pressure": 4.7,
            "sensor_fault": False,
        }
        for index in range(1, 11)
    ]
    encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    for mode in ("edge", "fog", "cloud"):
        elapsed = []
        for _ in range(iterations):
            started = time.perf_counter()
            if mode == "edge":
                processed = sum(row["flow"] > 12.0 for row in payload)
            elif mode == "fog":
                processed = [sum(row["flow"] > 12.0 for row in payload[offset:offset + 5])
                             for offset in (0, 5)]
            else:
                decoded = json.loads(encoded)
                processed = sum(row["flow"] > 12.0 for row in decoded)
            if processed is None:
                raise RuntimeError(f"{mode} processor did not produce a result")
            elapsed.append((time.perf_counter() - started) * 1000)
        compute_ms = float(np.mean(elapsed))
        payload_kb = len(encoded) / 1024
        rows.append({
            "mode": mode,
            "compute_ms": round(compute_ms, 3),
            "modeled_network_ms": logical_delay_ms[mode],
            "estimated_total_ms": round(compute_ms + logical_delay_ms[mode], 3),
            "payload_kb_per_update": round(payload_kb, 3),
        })
    return rows
