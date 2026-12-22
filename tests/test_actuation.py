from app.control import decide_action
from simulation.network import WaterNetwork


def test_major_leak_closes_valve():
    network = WaterNetwork()
    ranked = [{
        "segment": "S7", "score": 0.99, "confidence": 0.99,
        "evidence": "test", "anomaly": True, "critical": True,
    }]
    action = decide_action(ranked, network)
    assert action is not None
    assert action.action == "closed"
    assert "V_B" in network.closed_valves


def test_manual_override_prevents_action():
    network = WaterNetwork()
    ranked = [{
        "segment": "S7", "score": 0.99, "confidence": 0.99,
        "evidence": "test", "anomaly": True, "critical": True,
    }]
    action = decide_action(ranked, network, manual_override=True)
    assert action is None


def test_noncritical_anomaly_does_not_close_valve():
    network = WaterNetwork()
    ranked = [{
        "segment": "S7", "score": 0.99, "confidence": 0.99,
        "evidence": "minor pattern", "anomaly": True, "critical": False,
    }]
    assert decide_action(ranked, network) is None
