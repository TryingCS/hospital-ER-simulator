# Hospital Emergency Room — Triage Simulator
![](image.png)
Discrete-event simulation of an emergency room: patients arrive at random, a
triage nurse assigns a severity level (critical / urgent / mild), patients wait
in priority queues and doctors treat them in priority order (FIFO inside a
level). The project measures waiting times, queue lengths and doctor
utilisation, compares four configurations and validates the engine against
M/M/c queueing theory.

Course: *Modélisation et simulation* — discrete, dynamic, stochastic systems;
queueing models; performance evaluation; random number generation; simulation
result analysis and validation.

## Installation

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

## Report

`REPORT.md` is the course report. Its data tables are generated: the build
command runs the experiments in `experiments.py`, writes `results/scenarios.csv`,
`results/doctors_sweep.csv`, `results/validation.csv` and
`results/abandonment.csv`, draws `report_assets/fig1..3.png` from those files,
replaces the table text between the `<!-- BEGIN name -->` / `<!-- END name -->`
markers in `REPORT.md`, and writes `REPORT.pdf` with WeasyPrint. The prose in
`REPORT.md` is written by hand; the tables inside the markers must not be edited
by hand.

Dependencies: `simpy` (engine), `customtkinter` (GUI), `matplotlib` + `numpy`,
`markdown` + `weasyprint` (PDF report only).

## Usage

```bash
.venv/bin/python main.py                 # graphical simulator
.venv/bin/python main.py --cli           # one run, printed in the terminal
.venv/bin/python main.py --cli --scenario fifo --doctors 4 --hours 24
.venv/bin/python experiments.py --reps 5 # scenario table + M/M/c validation
.venv/bin/python experiments.py --csv results   # same, and export the four report tables to CSV
.venv/bin/python build_report.py        # run experiments -> results/*.csv -> charts -> tables -> REPORT.pdf
.venv/bin/python build_report.py --from-csv     # rebuild charts, tables and PDF without running the simulation
```

Useful `main.py` options: `--scenario {fifo,priority,fast_track}`, `--doctors`,
`--lambda-rate`, `--hours`, `--seed`, `--abandon-after 60`.

## Default configuration

| Parameter | Value |
|---|---|
| Simulation length | 8 h (24 h recommended for statistics) |
| Arrival rate λ | 18 patients / h |
| Interarrival | Exponential, mean 60/λ = 3.33 min |
| Doctors c | 3 |
| Severity mix | Critical 10 %, Urgent 30 %, Mild 60 % |
| Mean service time | Critical 12 min, Urgent 8 min, Mild 5 min (exponential) |
| Random seed | 42 (reproducible) |

Weighted mean service time E[S] = 6.6 min, so ρ = λ / (c · μ) = 0.66 → stable.

## Priority rules

* Non-preemptive: a doctor always finishes the current patient.
* When a doctor becomes free, the next patient is chosen by severity
  (1 > 2 > 3), FIFO inside a severity level.
* `fifo` ignores severity; `fast_track` dedicates one doctor to mild patients
  and leaves the others to critical + urgent patients.

## Scenarios compared by `experiments.py`

| Scenario | Description |
|---|---|
| A | FIFO, no priority (3 doctors) |
| B | Priority triage (3 doctors) — the proposed system |
| C | Fast-track lane: 2 doctors for critical/urgent, 1 for mild |
| D | Priority triage with 4 doctors |

## Indicators

Average / maximum / 95th-percentile waiting time, per severity and overall;
time in system (wait + service); time-averaged queue and system length;
maximum queue length; doctor utilisation; share of patients meeting the targets
(critical ≤ 15 min, urgent ≤ 45 min, mild ≤ 90 min); abandonment rate when the
optional rule is enabled.

## Validation

`experiments.py` disables priority and gives every patient the same exponential
service time, which turns the model into an M/M/c queue. It then compares the
simulated Wq, Lq, P(wait) and W with the exact Erlang-C formulas in `theory.py`
(several replications, with a 95 % interval on Wq). Simulated and theoretical
values agree within the replication error.

## GUI

Light theme. Left panel: sliders for λ, number of doctors, simulation length,
critical and urgent shares, playback speed; priority rule, random seed, optional
abandonment, live load ρ; Start/Pause and Restart. Right: waiting room with one
dot per waiting patient, doctor cards with their current state, live performance
indicators, and two charts (queue length by severity, cumulative average waiting
time).

**Compare runs & answers** (bottom card):

* *Save this run* keeps the current result in a table (average wait, critical
  wait, utilisation, share of critical patients seen within 15 min). The best
  saved run is highlighted.
* *Compare options* runs FIFO, priority, fast-track and priority with one more
  doctor at the current load, then shows them side by side.
* *Doctors needed* searches 1 to 8 doctors and reports the smallest number that
  keeps 95 % of critical patients within 15 min.
* The text next to the table answers the key questions in plain words (critical
  wait, compliance, utilisation, best option).


The simulation begins only when the user presses *Start* (or *Restart*). Changing a
setting updates the load label and marks the last run as old; the run does not
start again by itself.

## Files

```
main.py         entry point (GUI by default, --cli for the console)
config.py       all default parameters, scenario names, derived quantities
patient.py      Patient entity, severity levels and patient states
doctor.py       Doctor entity (idle / busy), utilisation
simulation.py   SimPy model: arrivals, priority queues, doctors, abandonment
statistics.py   performance indicators, confidence intervals, result object
theory.py       M/M/c (Erlang C) formulas used for validation
experiments.py  scenario comparison, validation, sweeps, CSV export
build_report.py one command: experiments -> CSV -> charts -> report tables -> REPORT.pdf
gui.py          CustomTkinter dashboard with matplotlib charts
REPORT.md       course report (tables between BEGIN/END markers are generated)
REPORT.pdf      generated report
results/        generated CSV tables of the report
report_assets/  generated charts (and the intermediate HTML)
```
