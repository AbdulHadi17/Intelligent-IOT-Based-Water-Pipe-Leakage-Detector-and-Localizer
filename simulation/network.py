from dataclasses import dataclass
from typing import Dict
import networkx as nx
import numpy as np


@dataclass
class Leak:
    segment: str
    severity: str = "minor"
    rate: float = 0.0


class WaterNetwork:
    def __init__(self, seed: int = 42):
        self.rng = np.random.default_rng(seed)
        self.graph = nx.Graph()
        self.segments = [
            "S1", "S2", "S3", "S4", "S5", "S6",
            "S7", "S8", "S9", "S10",
        ]
        self.buildings = ["B1", "B2", "B3", "B4", "B5", "B6"]
        self.valves = {
            "V_MAIN": ("J0", "J1"),
            "V_A": ("J1", "A1"),
            "V_B": ("J2", "BranchB1"),
            "V_C": ("J3", "C1"),
        }
        self.closed_valves = set()
        self.leak: Leak | None = None
        self.demand = {building: 1.0 for building in self.buildings}
        self.segment_edges = {}

        nodes = [
            "Reservoir", "J0", "J1", "J2", "J3",
            "A1", "A2", "BranchB1", "BranchB2", "C1", "C2",
            *self.buildings,
        ]
        self.graph.add_nodes_from(nodes)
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
        for u, v, segment in edges:
            self.graph.add_edge(u, v, segment=segment, length_m=100.0, upstream=u, downstream=v)
            self.segment_edges[segment] = (u, v)
        for endpoint, buildings in (
            ("A2", ("B1", "B2")),
            ("BranchB2", ("B3", "B4")),
            ("C2", ("B5", "B6")),
        ):
            for building in buildings:
                self.graph.add_edge(endpoint, building, segment=None, length_m=0.0)

    def set_demand(self, demand: Dict[str, float]) -> None:
        self.demand.update(demand)

    def inject_leak(self, segment: str, severity: str = "minor") -> None:
        if segment not in self.segments:
            raise ValueError(f"Unknown segment: {segment}")
        rate = {"minor": 0.6, "major": 2.2}.get(severity, 0.6)
        self.leak = Leak(segment=segment, severity=severity, rate=rate)

    def clear_leak(self) -> None:
        self.leak = None

    def set_valve(self, valve: str, closed: bool) -> bool:
        if valve not in self.valves:
            return False
        if closed:
            self.closed_valves.add(valve)
        else:
            self.closed_valves.discard(valve)
        return True

    def is_segment_isolated(self, segment: str) -> bool:
        branch_segments = {
            "V_A": {"S5", "S6"},
            "V_B": {"S7", "S8"},
            "V_C": {"S9", "S10"},
        }
        for valve, segments in branch_segments.items():
            if valve in self.closed_valves and segment in segments:
                return True
        if "V_MAIN" in self.closed_valves:
            return True
        return False

    def base_segment_flow(self, segment: str) -> float:
        branch_a = 0.0 if "V_A" in self.closed_valves else self.demand["B1"] + self.demand["B2"]
        branch_b = 0.0 if "V_B" in self.closed_valves else self.demand["B3"] + self.demand["B4"]
        branch_c = 0.0 if "V_C" in self.closed_valves else self.demand["B5"] + self.demand["B6"]
        flows = {
            "S1": branch_a + branch_b + branch_c,
            "S2": branch_a + branch_b + branch_c,
            "S3": branch_b + branch_c,
            "S4": branch_c,
            "S5": branch_a,
            "S6": branch_a,
            "S7": branch_b,
            "S8": branch_b,
            "S9": branch_c,
            "S10": branch_c,
        }
        return float(0.0 if "V_MAIN" in self.closed_valves else flows[segment])

    def _leak_affects_segment(self, segment: str) -> bool:
        if (
            not self.leak
            or self.is_segment_isolated(self.leak.segment)
            or self.is_segment_isolated(segment)
        ):
            return False
        if segment == self.leak.segment:
            return True
        leak_upstream, _ = self.segment_edges[self.leak.segment]
        candidate_upstream, candidate_downstream = self.segment_edges[segment]
        try:
            path = nx.shortest_path(self.graph, "Reservoir", leak_upstream)
        except nx.NetworkXNoPath:
            return False
        return candidate_upstream in path and candidate_downstream in path

    def _flow(self, segment: str, include_leak: bool) -> float:
        if self.is_segment_isolated(segment):
            return 0.0
        flow = self.base_segment_flow(segment)
        if include_leak and self.leak and self._leak_affects_segment(segment):
            flow += self.leak.rate
        return float(max(0.0, flow))

    def segment_flow(self, segment: str) -> float:
        return self._flow(segment, include_leak=True)

    def expected_snapshot(self) -> Dict[str, Dict[str, float]]:
        return self._make_snapshot(noise=0.0, include_leak=False)

    def _node_pressures(self, include_leak: bool) -> Dict[str, float]:
        pressures = {"Reservoir": 5.2}
        for upstream, downstream in nx.bfs_edges(self.graph, "Reservoir"):
            edge = self.graph[upstream][downstream]
            segment = edge.get("segment")
            if segment is None:
                pressures[downstream] = pressures[upstream]
                continue
            flow = self._flow(segment, include_leak=include_leak)
            pressure_drop = 0.02 * flow
            if (
                include_leak
                and self.leak
                and self.leak.segment == segment
                and not self.is_segment_isolated(segment)
            ):
                pressure_drop += self.leak.rate * (0.42 if self.leak.severity == "major" else 0.18)
            pressures[downstream] = max(0.0, pressures[upstream] - pressure_drop)
        return pressures

    def _make_snapshot(
        self,
        noise: float,
        include_leak: bool,
        sensor_fault: str | None = None,
        disconnected: str | None = None,
    ) -> Dict[str, Dict[str, float]]:
        node_pressures = self._node_pressures(include_leak)
        snapshot = {}
        for segment in self.segments:
            isolated = self.is_segment_isolated(segment)
            base_flow = 0.0 if isolated else self.base_segment_flow(segment)
            flow = self._flow(segment, include_leak)
            flow_noise = self.rng.normal(0.0, noise * max(base_flow, 1.0))
            upstream, downstream = self.segment_edges[segment]
            upstream_pressure = node_pressures[upstream]
            downstream_pressure = node_pressures[downstream]
            pressure = (upstream_pressure + downstream_pressure) / 2
            pressure_noise = self.rng.normal(0.0, noise * 1.2)
            reading = {
                "flow": max(0.0, flow + flow_noise),
                "pressure": max(0.0, pressure + pressure_noise),
                "upstream_pressure": max(0.0, upstream_pressure + pressure_noise),
                "downstream_pressure": max(0.0, downstream_pressure + pressure_noise),
                "available": True,
            }
            if segment == sensor_fault:
                reading["flow"] = max(0.0, reading["flow"] * 0.12)
                reading["pressure"] = min(8.0, reading["pressure"] + 1.8)
            if segment == disconnected:
                reading["available"] = False
            snapshot[segment] = reading
        return snapshot

    def snapshot(
        self,
        noise: float = 0.03,
        sensor_fault: str | None = None,
        disconnected: str | None = None,
    ) -> Dict[str, Dict[str, float]]:
        return self._make_snapshot(noise, include_leak=True, sensor_fault=sensor_fault, disconnected=disconnected)

