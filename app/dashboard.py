import time
from datetime import datetime
from html import escape

import streamlit as st
from streamlit_autorefresh import st_autorefresh

from app.control import decide_action
from app.detection import DetectionEngine
from app.evaluation import benchmark_modes, evaluate_holdout, evaluate_network_scenarios
from app.localization import localize
from app.storage import WaterStore
from mqtt.mqtt_client import MQTTDataGateway
from simulation.network import WaterNetwork
from simulation.scenarios import SCENARIOS


st.set_page_config(page_title="Intelligent Water Leakage System", layout="wide")
st.title("Intelligent IoT Water Leakage Detection")
st.markdown(
    "This is a **software simulation**, not a physical water network. Choose a test case on "
    "the left and press **Start**. The app creates simulated sensor readings, checks for a leak, "
    "ranks likely pipe segments, and can close a simulated valve."
)

@st.cache_data
def cached_evaluation():
    return evaluate_holdout(), evaluate_network_scenarios(), benchmark_modes()


def render_table(headers, rows):
    def cell(value):
        return escape(str(value)).replace("|", "\\|").replace("\n", " ")

    header_row = "| " + " | ".join(cell(header) for header in headers) + " |"
    separator = "| " + " | ".join("---" for _ in headers) + " |"
    body = [
        "| " + " | ".join(cell(value) for value in row) + " |"
        for row in rows
    ]
    st.markdown("\n".join([header_row, separator, *body]))


def initialize_state():
    if "network" not in st.session_state:
        st.session_state.network = WaterNetwork()
        st.session_state.engine = DetectionEngine()
        st.session_state.previous = None
        st.session_state.history = []
        st.session_state.alerts = []
        st.session_state.manual_override = False
        st.session_state.running = False
        st.session_state.current_scenario = "Normal operation"
        st.session_state.sensor_fault = None
        st.session_state.disconnected = None
        st.session_state.last_action = None
        st.session_state.gateway = MQTTDataGateway()
        st.session_state.store = WaterStore()
        st.session_state.latest_snapshot = None
        st.session_state.latest_detections = None
        st.session_state.latest_ranking = None
        st.session_state.latest_latency = None
    for key, default in {
        "latest_snapshot": None,
        "latest_detections": None,
        "latest_ranking": None,
        "latest_snapshot": None,
        "latest_latency": None,
    }.items():
        if key not in st.session_state:
            st.session_state[key] = default


initialize_state()

with st.sidebar:
    st.header("1. Choose a test case")
    st.caption("Start with **Major leak on S7** to see detection and valve isolation.")
    scenario_name = st.selectbox(
        "Scenario",
        [scenario.name for scenario in SCENARIOS],
        index=[scenario.name for scenario in SCENARIOS].index(st.session_state.current_scenario),
        disabled=st.session_state.running,
    )
    selected = next(s for s in SCENARIOS if s.name == scenario_name)

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Start", disabled=st.session_state.running):
            st.session_state.running = True
            st.session_state.current_scenario = scenario_name
            network = st.session_state.network
            network.clear_leak()
            network.closed_valves.clear()
            network.set_demand({building: 1.0 for building in network.buildings})
            st.session_state.previous = None
            st.session_state.history = []
            st.session_state.alerts = []
            st.session_state.last_action = None
            st.session_state.sensor_fault = None
            st.session_state.disconnected = None
            if selected.kind == "leak":
                network.inject_leak(selected.segment, selected.severity)
            elif selected.kind == "demand":
                network.set_demand({"B2": 4.5})
            elif selected.kind == "sensor_fault":
                st.session_state.sensor_fault = selected.segment
            elif selected.kind == "disconnected":
                st.session_state.disconnected = selected.segment
            else:
                network.set_demand({building: 1.0 for building in network.buildings})
    with col_b:
        if st.button("Stop", disabled=not st.session_state.running):
            st.session_state.running = False

    st.caption("Stop the simulation before choosing another scenario.")
    st.header("2. Optional controls")
    st.session_state.manual_override = st.toggle(
        "Manual override",
        value=st.session_state.manual_override,
        help="When on, the simulation will not automatically close a valve.",
    )

    mode = st.selectbox("Processing mode", ["edge", "fog", "cloud"])
    st.caption("Detection runs here; edge/fog/cloud network delays are simulated for comparison.")
    mqtt_enabled = st.toggle("Use MQTT sensor pipeline")
    broker = st.text_input("MQTT broker", "localhost")
    st.caption("MQTT is optional. Leave it off unless you have a Mosquitto broker running.")

    if mqtt_enabled:
        gateway = st.session_state.gateway
        if st.button("Connect MQTT"):
            gateway.broker = broker
            gateway.connect()
        st.caption("Connected" if gateway.connected else "Broker not connected")
        if gateway.last_error:
            st.warning(gateway.last_error)


if st.session_state.running:
    st_autorefresh(interval=1000, key="water-refresh")
    network = st.session_state.network
    snapshot = network.snapshot(
        sensor_fault=st.session_state.sensor_fault,
        disconnected=st.session_state.disconnected,
    )
    expected_snapshot = network.expected_snapshot()
    gateway = st.session_state.gateway
    mqtt_live = mqtt_enabled and gateway.connected
    if mqtt_live:
        published_count = gateway.publish_readings(snapshot)
        snapshot = gateway.drain_readings(network.segments)
        st.session_state.transport_status = (
            f"MQTT live: {published_count} simulated sensor readings published; "
            "analysis uses readings received back from the broker."
        )
    elif mqtt_enabled:
        st.session_state.transport_status = (
            "MQTT broker unavailable; using direct local simulation. "
            + (gateway.last_error or "Connect a broker to enable MQTT readings.")
        )
    else:
        st.session_state.transport_status = "Direct local simulation; MQTT is off."

    mqtt_warming_up = (
        mqtt_live
        and gateway.connected_at is not None
        and time.monotonic() - gateway.connected_at < 5.0
        and any(not reading.get("available", False) for reading in snapshot.values())
    )
    if mqtt_warming_up:
        st.session_state.transport_status = (
            "MQTT connected; waiting up to five seconds for the full sensor set before "
            "marking any sensor disconnected."
        )
    if not mqtt_live or (
        any(reading.get("available", False) for reading in snapshot.values())
        and not mqtt_warming_up
    ):
        processing_started = time.perf_counter()
        detections = st.session_state.engine.analyze(
            snapshot,
            st.session_state.previous,
            demand=sum(network.demand.values()),
            expected=expected_snapshot,
        )
        ranked = localize(
            snapshot,
            st.session_state.previous,
            detections,
            graph=network.graph,
            expected=expected_snapshot,
        )
        local_processing_ms = (time.perf_counter() - processing_started) * 1000
        modeled_transit_ms = {"edge": 0.0, "fog": 5.0, "cloud": 25.0}[mode]
        st.session_state.latest_latency = {
            "local_processing_ms": local_processing_ms,
            "modeled_transit_ms": modeled_transit_ms,
            "mode": mode,
        }

        action = decide_action(ranked, network, st.session_state.manual_override)
        if action:
            st.session_state.last_action = action
            st.session_state.alerts.insert(
                0,
                {
                    "time": datetime.now().strftime("%H:%M:%S"),
                    "alert": action.reason,
                    "action": action.action,
                    "valve": action.valve,
                },
            )
            st.session_state.store.record_alert(
                st.session_state.current_scenario,
                action.reason,
                action.action,
                action.valve,
            )

        for segment, reading in snapshot.items():
            if reading.get("available", True):
                st.session_state.history.append({
                    "time": datetime.now(),
                    "segment": segment,
                    "flow": reading["flow"],
                    "pressure": reading["pressure"],
                    "confidence": detections[segment].confidence,
                })
        st.session_state.previous = snapshot
        st.session_state.history = st.session_state.history[-600:]
        st.session_state.latest_snapshot = snapshot
        st.session_state.latest_detections = detections
        st.session_state.latest_ranking = ranked
        st.session_state.store.record_snapshot(
            st.session_state.current_scenario,
            snapshot,
            detections,
        )
    else:
        st.session_state.transport_status = "Waiting for sensor messages from MQTT broker..."


network = st.session_state.network
status_col, scenario_col, readings_col = st.columns(3)
status_col.metric("Simulation", "RUNNING" if st.session_state.running else "STOPPED")
scenario_col.metric(
    "Active scenario" if st.session_state.running else "Scenario selected",
    st.session_state.current_scenario if st.session_state.running else scenario_name,
)
readings_col.metric("Pipe segments monitored", len(network.segments))
if not st.session_state.running:
    st.info("To begin: use the left sidebar, choose a scenario, then click **Start**. "
            "The live readings and detection results update about once per second.")
else:
    st.success("Simulation is running. Readings are refreshed every second; see the Live Network tab.")
if st.session_state.get("transport_status"):
    st.caption(st.session_state.transport_status)
    gateway = st.session_state.gateway
    if mqtt_enabled and gateway.publish_count:
        delivery_rate = gateway.acknowledged_count / gateway.publish_count
        average_ack_ms = (
            sum(gateway.delivery_latency_ms) / len(gateway.delivery_latency_ms)
            if gateway.delivery_latency_ms else 0.0
        )
        st.caption(
            f"MQTT QoS 1 broker acknowledgements: {delivery_rate:.1%} "
            f"({gateway.acknowledged_count}/{gateway.publish_count}); "
            f"mean broker-ack latency {average_ack_ms:.2f} ms."
        )

scenario_guidance = {
    "normal": (
        "No fault is added. This is the normal-use comparison case.",
        "No pipe should be flagged as a leak.",
    ),
    "leak": (
        f"A {selected.severity} simulated leak is added to pipe {selected.segment}.",
        "The target pipe is highlighted on the map. A detected leak appears red; a "
        "major leak may also close its virtual branch valve.",
    ),
    "demand": (
        "Building B2 uses more water. The pipes are not damaged in this test.",
        "B2 is highlighted on the map. The detector should treat the extra use as "
        "demand, not as a leak.",
    ),
    "sensor_fault": (
        f"The sensor on pipe {selected.segment} reports faulty measurements; this "
        "test does not add a pipe leak.",
        "The target pipe is highlighted. Check Sensor Health for a suspected sensor fault.",
    ),
    "disconnected": (
        f"The sensor on pipe {selected.segment} stops sending readings.",
        "The target pipe is highlighted. Check Sensor Health for a disconnected or stale sensor.",
    ),
}
scenario_description, scenario_expected = scenario_guidance[selected.kind]
with st.container(border=True):
    st.subheader(f"Scenario preview: {selected.name}")
    preview_setup, preview_result = st.columns(2)
    preview_setup.markdown("**What the simulation changes**")
    preview_setup.write(scenario_description)
    preview_result.markdown("**What to look for**")
    preview_result.write(scenario_expected)
    st.caption(
        "Map key: gold = selected test location; red = leak detected; dashed = "
        "virtual valve closed; highlighted B2 = increased water use."
    )

tabs = st.tabs(["Live Network", "Detection and Localization", "Evaluation", "Persistent History"])

with tabs[0]:
    network = st.session_state.network
    st.subheader("Network map")
    st.caption(
        "Arrows show pipe direction. Gold marks the selected test location; red "
        "marks detected leaks; dashed edges are isolated by a closed virtual valve."
    )
    flagged = {
        segment
        for segment, result in (st.session_state.latest_detections or {}).items()
        if result.anomaly
    }
    valve_segments = {
        "V_MAIN": "S2",
        "V_A": "S5",
        "V_B": "S7",
        "V_C": "S9",
    }
    closed_segments = {
        valve_segments[valve]
        for valve in network.closed_valves
        if valve in valve_segments
    }
    if "V_MAIN" in network.closed_valves:
        closed_segments.update(network.segments)
    edges = [
        ("Reservoir", "J0", "S1"),
        ("J0", "J1", "S2"),
        ("J1", "J2", "S3"),
        ("J2", "J3", "S4"),
        ("J1", "A1", "S5"),
        ("A1", "A2", "S6"),
        ("J2", "BranchB1", "S7"),
        ("BranchB1", "BranchB2", "S8"),
        ("J3", "C1", "S9"),
        ("C1", "C2", "S10"),
    ]
    graph_lines = [
        "digraph water_network {",
        '  graph [rankdir=LR, bgcolor="transparent", nodesep=0.5, ranksep=0.8];',
        '  node [shape=box, style="rounded,filled", fillcolor="#E3F2FD", color="#1976D2", fontname="Arial"];',
        '  edge [fontname="Arial", fontsize=10, arrowsize=0.7, penwidth=2, color="#607D8B"];',
    ]
    for source, target, segment in edges:
        edge_color = "#D32F2F" if segment in flagged else "#607D8B"
        selected_test_location = segment == selected.segment
        if selected_test_location and segment not in flagged:
            edge_color = "#F9A825"
        style = "dashed" if segment in closed_segments else "solid"
        label = segment
        if selected_test_location:
            label += " (test)"
        if segment in closed_segments:
            label += " (isolated)"
        penwidth = 4 if selected_test_location or segment in flagged else 2
        graph_lines.append(
            f'  "{source}" -> "{target}" [label="{label}", color="{edge_color}", '
            f'style="{style}", penwidth={penwidth}];'
        )
    graph_lines.extend([
        '  node [shape=ellipse, style="filled", fillcolor="#FFF3E0", color="#EF6C00"];',
        '  "A2" -> "B1" [style=dotted, label="demand"];',
        '  "A2" -> "B2" [style=dotted, label="demand"];',
        '  "BranchB2" -> "B3" [style=dotted, label="demand"];',
        '  "BranchB2" -> "B4" [style=dotted, label="demand"];',
        '  "C2" -> "B5" [style=dotted, label="demand"];',
        '  "C2" -> "B6" [style=dotted, label="demand"];',
    ])
    if selected.kind == "demand":
        graph_lines.append(
            '  "B2" [label="B2 (high use)", fillcolor="#FFE082", '
            'color="#F9A825", penwidth=3];'
        )
    graph_lines.append("}")
    st.graphviz_chart("\n".join(graph_lines), width="stretch")

    st.subheader("Valve controls")
    st.caption("These buttons open or close simulated valves; they do not control real equipment.")
    for valve in network.valves:
        closed = valve in network.closed_valves
        st.write(f"**{valve}:** {'CLOSED' if closed else 'OPEN'}")
        if st.button(f"{'Open' if closed else 'Close'} {valve}", key=f"button-{valve}"):
            network.set_valve(valve, not closed)
            st.rerun()

    st.subheader("Alerts")
    if st.session_state.alerts:
        render_table(
            ["Time", "Alert", "Action", "Valve"],
            [[row["time"], row["alert"], row["action"], row["valve"]]
             for row in st.session_state.alerts],
        )
    else:
        st.info("No automatic valve action has been recorded.")

    if st.session_state.latest_detections is not None:
        current_snapshot = st.session_state.latest_snapshot or {}
        sensor_rows = [
            [
                segment,
                "Disconnected / stale" if not current_snapshot.get(segment, {}).get("available", True)
                else "Fault suspected" if result.kind == "sensor_fault"
                else "Online",
            ]
            for segment, result in st.session_state.latest_detections.items()
        ]
        st.subheader("Sensor health")
        render_table(["Sensor", "State"], sensor_rows)

    if st.session_state.history:
        history = st.session_state.history
        history_segments = {}
        for row in history:
            history_segments[row["segment"]] = row
        latest = list(history_segments.values())
        st.subheader("Latest sensor readings")
        render_table(
            ["Pipe", "Flow", "Pressure", "Confidence"],
            [[row["segment"], f'{row["flow"]:.2f}', f'{row["pressure"]:.2f}',
              f'{row["confidence"]:.1%}']
             for row in sorted(latest, key=lambda item: item["segment"])],
        )
        st.caption("Flow is the simulated water movement in a pipe segment. Pressure is the "
                   "simulated pressure reading. Confidence is the detector's estimate, not a guarantee.")
    else:
        st.info("Start the simulation to begin collecting readings.")

with tabs[1]:
    st.subheader("Anomaly detection")
    st.caption("An anomaly is a reading pattern that differs from expected operation. "
               "The segment ranking is a lead for this simulation, not a field diagnosis.")
    if st.session_state.latest_detections is not None:
        detections = st.session_state.latest_detections
        ranked = st.session_state.latest_ranking
        anomaly_rows = [result for result in detections.values() if result.anomaly]

        if anomaly_rows:
            st.warning(f"Possible leak pattern flagged in {len(anomaly_rows)} sensor segment(s). "
                       "Check the evidence table and ranked segments below.")
        elif st.session_state.sensor_fault or st.session_state.disconnected:
            st.warning("A sensor issue is injected in this test case. Review sensor evidence below; "
                       "a sensor problem is not by itself proof of a pipe leak.")
        else:
            st.success("No leak pattern is currently flagged by the detector.")

        if ranked:
            metric_col1, metric_col2, metric_col3 = st.columns(3)
            metric_col1.metric("Highest-ranked segment", ranked[0]["segment"])
            metric_col2.metric("Ranking score", f'{ranked[0]["confidence"]:.1%}')
            metric_col3.metric("Anomalous sensors", len(anomaly_rows))

            st.subheader("Segment ranking")
            st.caption("Higher score means the segment has more evidence relative to other segments. "
                       "A high rank alone does not mean a leak was confirmed.")
            render_table(
                ["Pipe", "Score", "Confidence", "Critical", "Evidence"],
                [[row["segment"], row["score"], f'{row["confidence"]:.1%}',
                  "Yes" if row["critical"] else "No", row["evidence"]]
                 for row in ranked],
            )
        else:
            st.warning("No live sensors are available to rank. Check MQTT sensor messages.")
        st.subheader("Sensor evidence")
        evidence = [
            {
                "segment": segment,
                "anomaly": result.anomaly,
                "confidence": result.confidence,
                "kind": result.kind,
                "evidence": result.evidence,
            }
            for segment, result in detections.items()
        ]
        render_table(
            ["Pipe", "Anomaly", "Confidence", "Type", "Evidence"],
            [[row["segment"], "Yes" if row["anomaly"] else "No",
              f'{row["confidence"]:.1%}', row["kind"], row["evidence"]]
             for row in evidence],
        )
    else:
        st.info("No readings yet. Choose a test case and press **Start** in the sidebar.")

with tabs[2]:
    st.subheader("Evaluation summary")
    st.caption("Classification metrics use separate generated training and test sets. Network "
               "localization and valve metrics come from repeated simulated leak trials.")
    holdout, scenario_results, benchmark = cached_evaluation()
    st.markdown("**Hybrid detector (held-out synthetic test set)**")
    metric_cols = st.columns(4)
    for col, (name, value) in zip(metric_cols, holdout["hybrid"].items()):
        col.metric(name.replace("_", " ").title(), f"{value:.1%}")
    st.markdown("**Rule-only baseline (same held-out test set)**")
    baseline_cols = st.columns(4)
    for col, (name, value) in zip(baseline_cols, holdout["rule_baseline"].items()):
        col.metric(name.replace("_", " ").title(), f"{value:.1%}")
    st.markdown("**Scenario tests**")
    render_table(
        ["Metric", "Result"],
        [
            ["Localization accuracy", f'{scenario_results["localization_accuracy"]:.1%}'],
            ["Critical valve response success", f'{scenario_results["valve_response_success_rate"]:.1%}'],
            ["Mean detection compute time", f'{scenario_results["mean_detection_latency_ms"]:.3f} ms'],
            ["Demand surge incorrectly flagged", "Yes" if scenario_results["demand_surge_flagged_as_leak"] else "No"],
            ["Injected sensor fault identified", "Yes" if scenario_results["sensor_fault_detected"] else "No"],
            ["Leak trials", scenario_results["leak_trials"]],
        ],
    )
    gateway = st.session_state.gateway
    if gateway.publish_count:
        ack_rate = gateway.acknowledged_count / gateway.publish_count
        ack_latency = (
            sum(gateway.delivery_latency_ms) / len(gateway.delivery_latency_ms)
            if gateway.delivery_latency_ms else 0.0
        )
        st.caption(
            f"MQTT observed QoS 1 broker acknowledgement rate: {ack_rate:.1%}; "
            f"mean broker acknowledgement latency: {ack_latency:.2f} ms. "
            "These are broker acknowledgements, not an end-to-end subscriber guarantee."
        )
    else:
        st.caption("MQTT delivery rate and latency: not measured (no MQTT messages published in this session).")

    st.subheader("Logical processing benchmark")
    render_table(
        ["Mode", "Measured local compute (ms)", "Modeled network delay (ms)",
         "Estimated total (ms)", "Payload (KB/update)"],
        [[row["mode"].title(), row["compute_ms"], row["modeled_network_ms"],
          row["estimated_total_ms"], row["payload_kb_per_update"]]
         for row in benchmark],
    )
    if st.session_state.get("latest_latency"):
        latency = st.session_state.latest_latency
        st.caption(
            f"Current {latency['mode']} cycle: {latency['local_processing_ms']:.3f} ms "
            f"measured in this process + {latency['modeled_transit_ms']:.1f} ms modeled "
            "tier delay. Fog/cloud are logical tiers, not separate devices."
        )

with tabs[3]:
    st.subheader("Saved sensor readings")
    st.caption("Readings and alerts are saved in a local SQLite database across app restarts.")
    saved_readings = st.session_state.store.recent_readings(500)
    st.download_button(
        "Download readings as CSV",
        data=st.session_state.store.readings_csv(),
        file_name="water-readings.csv",
        mime="text/csv",
    )
    if saved_readings:
        render_table(
            ["Recorded (UTC)", "Scenario", "Sensor", "Available", "Flow", "Pressure",
             "Anomaly", "Type", "Confidence"],
            [
                [
                    row["recorded_at"],
                    row["scenario"],
                    row["sensor_id"],
                    "Yes" if row["available"] else "No",
                    "" if row["flow"] is None else f'{row["flow"]:.2f}',
                    "" if row["pressure"] is None else f'{row["pressure"]:.2f}',
                    "Yes" if row["anomaly"] else "No",
                    row["kind"],
                    f'{row["confidence"]:.1%}',
                ]
                for row in saved_readings
            ],
        )
    else:
        st.info("No readings have been saved yet. Start a simulation to collect records.")

    st.subheader("Saved alerts")
    saved_alerts = st.session_state.store.recent_alerts(100)
    if saved_alerts:
        render_table(
            ["Recorded (UTC)", "Scenario", "Alert", "Action", "Valve"],
            [[row["recorded_at"], row["scenario"], row["alert"], row["action"], row["valve"]]
             for row in saved_alerts],
        )
    else:
        st.info("No valve-action alerts have been saved yet.")


if st.session_state.running:
    st.caption("Simulation is running. Data refreshes every second.")
