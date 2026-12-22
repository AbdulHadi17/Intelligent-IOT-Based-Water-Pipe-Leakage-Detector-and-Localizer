from typing import Dict


def localize(
    snapshot: Dict[str, Dict[str, float]],
    previous: Dict[str, Dict[str, float]] | None,
    detections: Dict[str, object],
    graph=None,
    expected: Dict[str, Dict[str, float]] | None = None,
):
    ranked = []
    for segment, reading in snapshot.items():
        detection = detections[segment]
        if not reading.get("available", True):
            continue
        flow_delta = 0.0
        pressure_delta = 0.0
        if previous and segment in previous:
            flow_delta = reading["flow"] - previous[segment]["flow"]
            pressure_delta = reading["pressure"] - previous[segment]["pressure"]

        expected_reading = expected.get(segment, {}) if expected else {}
        flow_residual = max(0.0, reading["flow"] - expected_reading.get("flow", reading["flow"]))
        local_pressure_loss = 0.0
        if graph is not None and segment in expected_reading and "upstream_pressure" in reading:
            edge = next(
                (
                    attributes
                    for _, _, attributes in graph.edges(data=True)
                    if attributes.get("segment") == segment
                ),
                None,
            )
            if edge:
                upstream_error = (
                    expected_reading.get("upstream_pressure", reading["upstream_pressure"])
                    - reading["upstream_pressure"]
                )
                downstream_error = (
                    expected_reading.get("downstream_pressure", reading["downstream_pressure"])
                    - reading["downstream_pressure"]
                )
                local_pressure_loss = max(0.0, downstream_error - upstream_error)
        gradient_residual = local_pressure_loss
        if not gradient_residual and "upstream_pressure" in reading and "downstream_pressure" in reading:
            measured_gradient = reading["upstream_pressure"] - reading["downstream_pressure"]
            expected_gradient = (
                expected_reading.get("upstream_pressure", reading["upstream_pressure"])
                - expected_reading.get("downstream_pressure", reading["downstream_pressure"])
            )
            gradient_residual = max(0.0, measured_gradient - expected_gradient)
        flow_score = min(1.0, max(abs(flow_delta) / 2.0, flow_residual / 2.0))
        pressure_score = min(1.0, max(abs(pressure_delta) / 0.5, gradient_residual / 0.4))
        ml_score = getattr(detection, "confidence", 0.0)
        flagged_score = max(0.0, min(1.0, ml_score))
        score = 0.45 * flow_score + 0.45 * pressure_score + 0.10 * flagged_score
        ranked.append({
            "segment": segment,
            "score": round(float(score), 3),
            "confidence": round(float(min(0.99, score)), 3),
            "evidence": detection.evidence,
            "anomaly": detection.anomaly,
            "critical": detection.critical,
        })

    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ranked

