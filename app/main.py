import argparse
import time
from simulation.network import WaterNetwork
from app.detection import DetectionEngine
from mqtt.mqtt_client import MQTTDataGateway


def main():
    parser = argparse.ArgumentParser(description="Run a live IoT water leak simulation")
    parser.add_argument("--segment", default="S5")
    parser.add_argument("--severity", choices=["minor", "major"], default="major")
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--broker", default="localhost")
    args = parser.parse_args()

    network = WaterNetwork()
    engine = DetectionEngine()
    gateway = MQTTDataGateway(args.broker)
    connected = gateway.connect()
    previous = None
    network.inject_leak(args.segment, args.severity)

    print(f"Simulating {args.severity} leak on {args.segment}")
    print(f"MQTT broker: {'connected' if connected else 'not available'}")
    deadline = time.time() + args.duration
    while time.time() < deadline:
        snapshot = network.snapshot()
        detections = engine.analyze(
            snapshot,
            previous,
            demand=sum(network.demand.values()),
            expected=network.expected_snapshot(),
        )
        previous = snapshot
        anomalous = [(segment, result.confidence) for segment, result in detections.items() if result.anomaly]
        print(f"{time.strftime('%H:%M:%S')} anomalies={anomalous}")
        if gateway.connected:
            gateway.publish("water/network/status", {"anomalies": [x[0] for x in anomalous]})
            gateway.publish_readings(snapshot)
        time.sleep(1)
    gateway.stop()


if __name__ == "__main__":
    main()
