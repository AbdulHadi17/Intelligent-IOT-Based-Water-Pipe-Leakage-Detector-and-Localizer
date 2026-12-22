from app.detection import DetectionEngine
from app.control import decide_action
from app.localization import localize
from simulation.network import WaterNetwork


def test_detection_training_and_analyze():
    engine = DetectionEngine()
    engine.train_default()
    snapshot = {
        "S1": {"flow": 16.0, "pressure": 3.0},
        "S2": {"flow": 12.0, "pressure": 4.6},
    }
    previous = {
        "S1": {"flow": 10.0, "pressure": 4.8},
        "S2": {"flow": 11.0, "pressure": 4.7},
    }
    detections = engine.analyze(snapshot, previous, demand=6.0)
    assert "S1" in detections
    ranked = localize(snapshot, previous, detections)
    assert ranked[0]["segment"] in snapshot


def test_sensor_fault_is_not_reported_as_leak():
    engine = DetectionEngine()
    engine.train_default()
    snapshot = {"S3": {"flow": 0.1, "pressure": 8.0}}
    detections = engine.analyze(
        snapshot,
        None,
        demand=6.0,
        expected={"S3": {"flow": 10.0, "pressure": 4.8}},
    )
    assert detections["S3"].anomaly is False
    assert detections["S3"].kind == "sensor_fault"


def test_demand_surge_is_accounted_for_in_expected_readings():
    network = WaterNetwork(seed=15)
    network.set_demand({"B2": 4.5})
    expected = network.expected_snapshot()
    snapshot = network.snapshot(noise=0)
    engine = DetectionEngine()
    detections = engine.analyze(
        snapshot,
        None,
        demand=sum(network.demand.values()),
        expected=expected,
    )
    assert not any(result.anomaly for result in detections.values())


def test_missing_sensor_is_reported_as_sensor_fault_not_leak():
    engine = DetectionEngine()
    detections = engine.analyze(
        {"S9": {"available": False}},
        None,
        demand=6.0,
    )
    assert not detections["S9"].anomaly
    assert detections["S9"].kind == "sensor_fault"


def test_major_leak_is_detected_and_localized_against_expected_readings():
    network = WaterNetwork(seed=10)
    network.inject_leak("S7", "major")
    engine = DetectionEngine()
    normal_baseline = network.expected_snapshot()
    snapshot = network.snapshot(noise=0)

    detections = engine.analyze(
        snapshot,
        None,
        demand=sum(network.demand.values()),
        expected=normal_baseline,
    )
    ranking = localize(snapshot, None, detections, graph=network.graph, expected=normal_baseline)

    assert detections["S7"].anomaly
    assert ranking[0]["segment"] == "S7"
    assert ranking[0]["critical"]
    action = decide_action(ranking, network)
    assert action is not None and action.valve == "V_B"
    assert network.segment_flow("S7") == 0


def test_minor_leak_is_localized_but_does_not_trigger_automatic_isolation():
    network = WaterNetwork(seed=42)
    network.inject_leak("S7", "minor")
    expected = network.expected_snapshot()
    snapshot = network.snapshot(noise=0)
    engine = DetectionEngine()
    detections = engine.analyze(
        snapshot,
        None,
        demand=sum(network.demand.values()),
        expected=expected,
    )
    ranking = localize(snapshot, None, detections, graph=network.graph, expected=expected)

    assert ranking[0]["segment"] == "S7"
    assert detections["S7"].anomaly
    assert not detections["S7"].critical
    assert decide_action(ranking, network) is None
    assert not network.closed_valves
