from simulation.network import WaterNetwork


def test_network_has_segments_and_buildings():
    network = WaterNetwork(seed=1)
    assert len(network.segments) == 10
    assert len(network.buildings) == 6


def test_leak_changes_segment_snapshot():
    network = WaterNetwork(seed=1)
    normal = network.snapshot(noise=0)["S7"]["flow"]
    network.inject_leak("S7", "major")
    leaked = network.snapshot(noise=0)["S7"]["flow"]
    assert leaked > normal


def test_valve_can_isolate_segment():
    network = WaterNetwork(seed=1)
    assert network.set_valve("V_B", True)
    assert network.is_segment_isolated("S7") is True


def test_graph_contains_six_building_demand_nodes_and_ten_metered_segments():
    network = WaterNetwork(seed=1)
    assert set(network.buildings).issubset(network.graph.nodes)
    assert sum(data.get("segment") is not None for _, _, data in network.graph.edges(data=True)) == 10


def test_branch_valve_updates_upstream_flow_to_match_remaining_demand():
    network = WaterNetwork(seed=1)
    assert network.segment_flow("S1") == 6.0
    network.set_valve("V_B", True)
    assert network.segment_flow("S1") == 4.0
    assert network.segment_flow("S7") == 0.0


def test_leak_flow_imbalance_propagates_upstream_until_isolated():
    network = WaterNetwork(seed=1)
    network.inject_leak("S7", "major")
    assert network.segment_flow("S1") == 8.2
    assert network.segment_flow("S3") == 6.2
    assert network.segment_flow("S7") == 4.2
    network.set_valve("V_B", True)
    assert network.segment_flow("S1") == 4.0
    assert network.segment_flow("S7") == 0.0
