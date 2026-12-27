# Intelligent IoT Water Leakage Detection.

This project is a **classroom software simulation** of a water-network monitoring
system. It simulates flow and pressure sensors, looks for leak-like patterns, ranks
the most suspicious pipe segment, and can close a **virtual** valve. It does not
connect to real pipes, sensors, pumps, or valves.

## Beginner's guide

Think of this application as a small pretend water system. It makes up sensor
readings for pipes, checks whether those readings look unusual, points to the pipe
that looks most suspicious, and can close a pretend valve. **Nothing here measures
or controls real plumbing.**

In simple terms, it:

1. Creates a map of pipes and buildings.
2. Makes simulated flow and pressure readings.
3. Adds the test problem you selected, such as a leak or a faulty sensor.
4. Compares the readings with what the simulation expects.
5. Shows the suspicious pipe and, for a serious simulated leak, may close a
   virtual valve.
6. Saves readings and automatic valve alerts in a local database.

Some useful words:

- **Flow:** how much water the simulation says is moving through a pipe.
- **Pressure:** how strongly the simulated water is pushing inside the pipe.
- **Sensor:** a pretend device that reports flow and pressure.
- **Anomaly:** a reading that looks unusual. An anomaly is a warning to investigate,
  not proof of a real leak.
- **Localization:** choosing which pipe segment looks most likely to have the
  problem.
- **Virtual valve:** a button or automatic action that changes the simulation only.

## What happens when it runs?

The application follows this loop:

1. **Simulate the network.** A small pipe network has a reservoir, 10 metered pipe
   segments, three branches, and six building demand points. The simulation produces noisy flow and
   pressure readings.
2. **Inject a test case.** You can choose normal operation, a minor or major leak,
   a demand surge, a sensor fault, or a simulated disconnected sensor.
3. **Send/receive readings.** By default, the dashboard analyzes readings locally.
   With Mosquitto connected, simulated sensor messages are published to MQTT and the
   dashboard analyzes the messages received back from the broker.
4. **Detect and localize.** Flow residuals, pressure deficits, pressure loss across
   each graph edge, and optional ML scores are combined to flag and rank pipe
   segments.
5. **Show or take action.** A sensor-evidence-based critical-leak decision can
   close a virtual valve. The simulator then updates downstream flows and pressure.
   Minor leak patterns raise detection but do not automatically isolate.

The Streamlit dashboard has four tabs:

- **Live Network:** visual network diagram, valve controls, alerts, and latest
  simulated sensor readings.
- **Detection and Localization:** anomaly status, ranked pipe segments, scores, and
  the evidence used by the detector.
- **Evaluation:** held-out synthetic precision/recall/F1/false-alarm results,
  simulated localization and valve success, measured detector compute time,
  optional MQTT broker acknowledgement statistics, and a logical edge/fog/cloud
  comparison. The tier network delay remains modeled, not measured on real devices.
- **Persistent History:** saved sensor readings and valve-action alerts, with CSV
  export for readings.

## Pipe layout

```text
Reservoir --S1-- J0 --S2-- J1 --S3-- J2 --S4-- J3
                         |             |             |
                        S5            S7            S9
                         |             |             |
                    A1--S6--A2    BranchB1--S8--BranchB2    C1--S10--C2
                         |  \              |  \             |  \
                        B1  B2            B3  B4           B5  B6
```

The six `B1`–`B6` building connections are demand points; dotted graph links are
unmetered service connections. Pipe IDs `S1` to `S10` are the metered segments.
The virtual branch valves are:

| Valve | Location | Branch segments affected |
|---|---|---|
| `V_MAIN` | Main line near `J0`–`J1` | The current simplified model treats this as isolating the whole network |
| `V_A` | Branch A | `S5`, `S6` |
| `V_B` | Branch B | `S7`, `S8` |
| `V_C` | Branch C | `S9`, `S10` |

The dashboard marks a flagged pipe in red and a valve-isolated pipe with a dashed
edge. Manual valve buttons affect only the simulation.

## Quick start on Windows

### Start the application

Open **PowerShell** and enter these commands. The first command changes into the
project folder. The install command is needed the first time only (or after
dependencies change). On this computer, Windows blocks the local `.venv` Python
program, so use the regular system `python` commands below.

```powershell
cd C:\Users\hadis\Desktop\IOT_Project
python -m pip install -e ".[dev]"
python -m streamlit run app/dashboard.py --server.port=8502
```

Leave that PowerShell window open while using the app. Streamlit prints a web
address; open **http://localhost:8502** in your browser. If the app is already open
at that address, use the existing page instead of starting another copy. If port
8502 is busy and you need a separate copy, change the command to
`--server.port=8503` and open `http://localhost:8503`.

On a computer where virtual environments are allowed, the equivalent `uv` workflow
is:

```powershell
uv sync --extra dev
uv run streamlit run app/dashboard.py --server.port=8502
```

Do not install packages into one Python and launch Streamlit from another. If
Windows blocks `.venv\Scripts\python.exe`, use the system-Python commands above.

The pure-Python-compatible detector fallback works without scikit-learn. To request
the optional Isolation Forest and Random Forest models, install the `ml` extra:

```powershell
python -m pip install -e ".[dev,ml]"
```

Or with uv:

```powershell
uv sync --extra dev --extra ml
```

### Walkthrough: see a major leak detected

1. In the left-hand sidebar, find **Scenario** and choose **Major leak on S7**.
2. Leave **Manual override** turned off so the demo is allowed to close its virtual
   valve. Leave **Use MQTT sensor pipeline** off; MQTT needs a separate broker and
   is not required for the demo.
   The **Scenario preview** above the tabs explains the selected test. On the map,
   the test location is highlighted in gold; after starting, a detected leak is red.
3. Click **Start**. The readings refresh about once a second.
4. On **Live Network**, look for pipe `S7` highlighted as suspicious, valve `V_B`
   marked **CLOSED**, and an alert explaining the automatic action. The map shows
   the simulated network; it is not a live map of real pipes.
5. Click **Detection and Localization**. This page explains which segments were
   flagged, which one ranked highest, and what evidence the detector used.
6. Click **Evaluation** to see results from generated test data. These numbers
   describe this simulator, not accuracy on real water pipes.
7. Click **Persistent History** to view saved readings and alerts. Use **Download
   readings as CSV** if you want a spreadsheet file.
8. Click **Stop** in the sidebar to pause new readings. To stop the web app itself,
   return to the PowerShell window and press **Ctrl+C**.

To try another scenario, click **Stop**, choose a different test in the sidebar,
then click **Start**:

- **Minor leak on S5:** should show leak evidence, but should not automatically
  close a valve.
- **Demand surge:** simulates increased water use; it is not meant to be a leak.
- **Sensor fault on S3:** simulates one sensor reporting bad measurements.
- **Disconnected sensor on S9:** simulates missing readings.
- **Normal operation:** provides a baseline without an injected problem.

Turning on **Manual override** prevents automatic valve closure. The **Processing
mode** selector changes the edge/fog/cloud comparison shown in the app; these modes
are simulated on one computer, not separate devices.

## Command-line simulation

The CLI prints simulated anomalies and publishes readings if an MQTT broker is
available:

```powershell
python -m app.main --segment S7 --severity major --duration 30
```

Options:

- `--segment`: a pipe ID from `S1` to `S10`
- `--severity`: `minor` or `major`
- `--duration`: run time in seconds
- `--broker`: MQTT hostname; defaults to `localhost`

The CLI is a sensor-publishing/detection demo. Valve control and the visual
localization workflow are implemented in the dashboard, not in this CLI loop.

## MQTT broker (optional)

The dashboard works without MQTT. To exercise the MQTT dashboard loop, start a local
broker first using Docker:

```powershell
docker compose up -d
```

Or, if Mosquitto is installed locally:

```powershell
mosquitto -v
```

The CLI publishes JSON readings to:

```text
water/sensors/<segment>/reading
```

Each reading includes `sensor_id`, a Unix `timestamp`, `flow`, `pressure`, and the
upstream/downstream pressure observations used for localization. The dashboard
subscribes to `water/sensors/+/reading`, publishes its simulated sensor stream, and
analyzes the broker-delivered readings. Sensors missing for five seconds are marked
disconnected/stale. The CLI also publishes an anomaly summary to
`water/network/status`. QoS 1 acknowledgements measure broker receipt; they do not
prove that every downstream subscriber processed the message.

The supplied broker config allows anonymous connections and is for local
demonstration only, not for an untrusted network.

## Detection and location logic

### Sensor simulation

The network is a tree. Segment baseline flow is the sum of the demand points
downstream of that segment; flow caused by a leak also appears on upstream
segments. Pressure starts at a reservoir value and loses a small amount along each
segment, with an additional pressure loss at the leak and propagation downstream.
Small random noise is added to readings. This is a more useful conservation-style
simulation, but still **not** a calibrated hydraulic solver.

The current simplified flow assignments are:

- `S1` and `S2`: total served demand
- `S3`: branch B plus branch C demand
- `S4`: branch C demand
- `S5` and `S6`: demand values `B1` + `B2`
- `S7` and `S8`: demand values `B3` + `B4`
- `S9` and `S10`: demand values `B5` + `B6`

### Detection

Rule checks look for flow above expected, pressure below expected, sudden flow
increases, pressure drops, and very low pressure. When expected readings are
available, a leak flag needs supporting flow and pressure evidence; without an
expected baseline, a flow increase and pressure drop must happen together. A sensor
fault is inferred from its inconsistent flow and pressure pattern; the detector is
not given the scenario's fault label. A disconnected sensor is identified from its
missing/stale telemetry.

Synthetic training data is generated in code; there is no externally collected
dataset. If scikit-learn is available, the detector trains an Isolation Forest and
a Random Forest. When the native library cannot be imported, the application uses
a pure-Python-compatible rule/model-score fallback. The fallback keeps the demo
usable, but it is **not equivalent to a trained Isolation Forest and Random Forest**.

### Localization and valve action

Every metered segment is an edge in a NetworkX graph with upstream and downstream
pressure observations. Localization scores flow imbalance and the additional
pressure loss across each edge, so downstream pressure drops do not automatically
make every downstream segment look like the leak. It returns a heuristic score and
ranked candidate, not a calibrated probability.

The valve controller requires a detected anomaly, a critical flow excess and a
large edge-local pressure deficit. It selects the associated virtual valve from the
top-ranked segment. Minor patterns do not trigger isolation; manual override blocks
automatic closure. This is still a simulation policy, not a validated safety
controller. Do not connect it to physical equipment.

## Feature completion checklist

This checklist describes the repository's current implementation, not the original
proposal's aspirational targets.

### Latest deterministic simulation run

The current system Python run used 1,200 generated training examples and 1,200
separate test examples for classification, plus 100 leak localization trials
(alternating minor and major leaks). It reported:

| Measure | Observed result | Proposal target |
|---|---:|---:|
| Hybrid detector recall | 99.8% | at least 90% |
| Hybrid detector precision | 99.6% | report |
| Hybrid detector F1 | 99.7% | report |
| Hybrid detector false-alarm rate | 0.3% | report |
| Demand-surge false-alarm rate | 0.8% | reduce false alarms |
| Segment localization accuracy | 100% (100 simulated trials) | at least 85% |
| Mean detector compute time | about 0.13 ms | detection within 5 seconds |
| Critical virtual-valve response success | 100% (50 simulated major leaks) | report |

These are reproducible **simulator-only** results from fixed generated-data seeds
on the fallback detector available on this Windows host. The detector now requires
corroborating flow and pressure residuals when expected readings are available,
which reduced false alarms while preserving simulated leak recall. These results
are not evidence of recall/localization on real pipes. The compute-time number
measures the detector function, not sensor-to-actuator end-to-end delay. MQTT
broker acknowledgement rate/latency is measured only when a broker is connected
and the dashboard sends readings.

### Implemented in the prototype

- [x] NetworkX tree with a reservoir, 10 metered segments, 3 branches, and 6
  building demand nodes.
- [x] Noisy simulated flow and pressure readings.
- [x] Leak flow imbalance propagates upstream; pressure loss propagates downstream.
- [x] Minor and major leak injection, demand surge, sensor-fault, and
  disconnected-sensor scenarios.
- [x] Rule-based checks using expected flow/pressure and changes between readings.
- [x] Hybrid flow/pressure rules and optional Isolation Forest/Random Forest path,
  with a fallback when native ML libraries are unavailable.
- [x] Graph-edge localization using segment flow residuals and upstream/downstream
  pressure loss.
- [x] Demand-surge and sensor-fault scenarios; sensor faults are diagnosed from
  measurements and missing MQTT readings become stale after a timeout.
- [x] Virtual valves, manual controls, a manual-override toggle, and flow updates
  after isolation.
- [x] Automatic valve isolation depends on critical leak evidence, not the injected
  severity label. Minor leak detections do not auto-close a valve.
- [x] Streamlit dashboard with live readings, alerts, detection, and evaluation
  views.
- [x] SQLite persistence for processed sensor readings and automatic valve alerts,
  with a dashboard history view and CSV reading export.
- [x] MQTT dashboard publish/subscribe loop and CLI MQTT publisher. Broker
  acknowledgements and stale sensor messages are tracked.
- [x] Held-out synthetic evaluation against a simple delta-only baseline; separate
  scenario trials report localization, valve success, demand-surge false alarms,
  sensor fault identification, and detector compute time.
- [x] Unit tests for simulation, MQTT payload ingestion/staleness, detection,
  localization, valve control, and evaluation.

### Partial, simplified, or not yet implemented

- [ ] **Physical hydraulic accuracy:** this is still a simplified tree simulation;
  it is not calibrated or validated against real water networks.
- [ ] **Real-world performance validation:** held-out scores are from synthetic
  data generated by this project. They do not establish performance on real
  sensors, networks, or leak patterns.
- [ ] **Actual distributed edge/fog/cloud deployment:** all processing runs in one
  application. Local compute time is measured, but fog/cloud network delay is
  modeled, not measured across separate devices.
- [ ] **End-to-end MQTT subscriber delivery guarantee:** QoS 1 broker PUBACK and
  local subscriber readings are observed, but remote subscriber processing is not
  acknowledged by the application.
- [ ] **Persisted model weights:** readings and alerts are saved, but trained model
  weights are not; the detector trains in memory when the application runs.
- [ ] **Production security/reliability:** no authentication, encrypted MQTT,
  durable broker setup, deployment hardening, or physical safety interlocks.

The current dashboard evaluation uses separate deterministic synthetic training
and test seeds and reports simulation-only scenario measurements. On the current
fallback path, the recorded held-out run met the proposal's recall and localization
targets, but those results are specific to this synthetic generator and are not
evidence of real-world accuracy. MQTT delivery metrics appear only after connecting
to a broker and publishing messages. A live broker integration test has not been
run because the local Docker daemon was unavailable during verification.

By default, the dashboard stores readings and alerts in
`data\water_demo.sqlite3` (ignored by Git). To use a different database, set
`WATER_DEMO_DB` before launching Streamlit:

```powershell
$env:WATER_DEMO_DB = "C:\path\to\water_demo.sqlite3"
python -m streamlit run app/dashboard.py --server.port=8502
```

## Tests

Run the unit tests with:

```powershell
python -m pytest -q
```

The test suite checks network topology and flow propagation, leak severity and
localization, manual/automatic virtual valve behavior, MQTT message parsing and
stale data, SQLite reading/alert persistence, and held-out/simulation evaluation.
It does not require a live broker, test a production MQTT network, or validate a
browser interaction end to end.

## Project structure

```text
app/
  dashboard.py       Streamlit user interface and simulation loop
  detection.py       Rules, synthetic training, and optional ML/fallback
  localization.py    Segment ranking heuristic
  control.py         Virtual valve decision
  evaluation.py      Synthetic metrics and logical benchmark
  storage.py         SQLite persistence and CSV export
  main.py            CLI simulation and MQTT publishing
simulation/
  network.py         Network topology, demands, leaks, readings, virtual valves
  scenarios.py      Dashboard test-scenario definitions
mqtt/
  mqtt_client.py     Paho MQTT gateway
tests/               Unit tests
mosquitto/           Local demo broker configuration
docker-compose.yml   Optional Mosquitto container
pyproject.toml       Dependencies and project commands
```

## Main tools

- Python 3.12+
- NetworkX for storing the network topology
- NumPy for noisy values and synthetic data
- Streamlit for the dashboard
- Paho MQTT for optional sensor publication
- scikit-learn as an optional ML dependency
- pytest for tests
