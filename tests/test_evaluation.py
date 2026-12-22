from app.evaluation import (
    benchmark_modes,
    evaluate_holdout,
    evaluate_network_scenarios,
    evaluate_predictions,
)


def test_evaluation_metrics():
    metrics = evaluate_predictions([0, 0, 1, 1], [0, 1, 1, 1])
    assert set(metrics) == {"precision", "recall", "f1", "false_alarm_rate"}


def test_benchmarks_have_all_modes():
    benchmark = benchmark_modes()
    assert {row["mode"] for row in benchmark} == {"edge", "fog", "cloud"}
    assert all(row["modeled_network_ms"] >= 0 for row in benchmark)


def test_holdout_evaluation_uses_surge_scenarios_and_reports_metrics():
    result = evaluate_holdout(samples=1200)
    assert result["hybrid"]["recall"] >= 0.98
    assert result["demand_surge_false_alarm_rate"] <= 0.01
    assert result["rule_baseline"]["recall"] < result["hybrid"]["recall"]


def test_network_trials_localize_and_isolate_critical_leaks():
    result = evaluate_network_scenarios(leak_trials=10)
    assert result["localization_accuracy"] >= 0.85
    assert result["valve_response_success_rate"] >= 0.95
    assert result["mean_detection_latency_ms"] < 5000
    assert result["demand_surge_flagged_as_leak"] is False
    assert result["sensor_fault_detected"] is True
