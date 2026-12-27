# Hospital Emergency Room — Triage Simulator

**Course report — Modelling and Simulation of Discrete, Dynamic, Stochastic Systems**

*As of 2026-12-09 · Freebuff*

[//]: # "toc"

---

## 1. Purpose of the project

An emergency room (ER) is a system where demand is random, service is random, and the
order in which patients are served decides who is safe. This project builds a simulator
of one ER, measures how long patients wait, and tests four ways to organise the work.

The simulator answers five questions that a hospital manager would ask:

1. How long does a critical patient wait, on average?
2. How many doctors do we need?
3. Is it better to add a doctor or to open a fast-track lane?
4. How busy are the doctors (utilisation)?
5. What share of critical patients is seen within 15 minutes?

The project also checks the simulation against queueing theory, so the numbers are not
only plausible but also correct within statistical error.

---

## 2. The system we model

### 2.1 The physical flow

```text
patient arrives  ->  triage assigns severity  ->  waits in a queue for that severity
      ->  a free doctor takes the patient  ->  treatment  ->  patient leaves
```

One arrival is one patient. One doctor is one server. A doctor treats one patient at a
time. The doors do not close: patients keep arriving for the whole simulated period.

### 2.2 Rules of the model

| Rule | Choice in the model | Why |
|---|---|---|
| Arrival process | Poisson, rate λ = 18 patients/hour | Arrivals are independent and happen at random (see §5) |
| Interarrival time | Exponential, mean 60/λ = 3.33 min | Direct consequence of the Poisson process |
| Severity mix | Critical 10 %, Urgent 30 %, Mild 60 % | Given in the course case |
| Service time | Exponential, mean 12 / 8 / 5 min per severity | Random treatment duration; exponential keeps the model Markovian |
| Doctors | c = 3, identical, one patient at a time | Given in the course case |
| Priority | Non-preemptive: 1 Critical, 2 Urgent, 3 Mild | A doctor never interrupts a treatment |
| Order inside a level | First in, first out (FIFO) | Fair between patients of equal severity |
| Run length | 8 h by default, 24 h or 72 h for statistics | One shift for the demo; longer runs for reliable means |
| Random seed | 42 by default | The same seed gives exactly the same run |

The load is ρ = λ / (c · μ). With the weighted mean service time
E[S] = 0.10×12 + 0.30×8 + 0.60×5 = 6.6 min, one doctor serves
μ = 60 / 6.6 = 9.09 patients/hour, so

ρ = 18 / (3 × 9.09) = 0.66.

ρ < 1 means the system is stable: the queue does not grow without limit. This is the
first check before any simulation result can be trusted.

### 2.3 What each part of the program represents

| File / object | Represents | Content |
|---|---|---|
| `patient.py` — `Patient` | One patient | Id, arrival time, severity, sampled service time, state, start and end of treatment, doctor who treated him |
| `patient.py` — `SEVERITIES` | The triage scale | 1 Critical, 2 Urgent, 3 Mild |
| `doctor.py` — `Doctor` | One doctor (a server) | Id, role (general or fast-track), state idle/busy, current patient, busy time, number treated |
| `simulation.py` — `EmergencyRoom` | The whole ER | SimPy environment, random generator, three queues, the doctors, counters, timeline |
| `_arrival_process` | The front door | Draws the next arrival time and the severity, creates the patient |
| `_doctor_process` | The treatment loop | Ask the queue for a patient, treat for the sampled time, update the counters |
| `_next_patient` | The triage rule | Chooses by severity, FIFO inside one severity; FIFO scenario ignores severity |
| `_abandon_watch` | Optional leaving rule | A mild patient gives up after N minutes of waiting |
| `_advance` | The clock | Moves simulated time forward and integrates queue length over time |
| `statistics.py` — `build_result` | The measurement instrument | Turns a finished run into waiting times, percentiles, queue lengths, utilisation |
| `theory.py` — `mmc_metrics` | The mathematical reference | Exact M/M/c formulas (Erlang C) used to validate the simulator |
| `experiments.py` | The laboratory | Runs the four scenarios, validation and sweeps, prints tables, exports CSV |
| `gui.py` | The dashboard | Sliders, live ward view, indicators, charts, run comparison |

### 2.4 Severity, targets and indicators

Each severity has a waiting-time target taken from triage practice: Critical ≤ 15 min,
Urgent ≤ 45 min, Mild ≤ 90 min. The main indicators are:

* **Average waiting time (Wq)** — minutes between arrival and the start of treatment.
  Only treated patients enter this average.
* **Maximum and 95th-percentile wait** — the tail, which matters more than the mean for
  critical care.
* **Time in system (W)** — waiting time plus treatment time.
* **Average queue length (Lq)** and **average number in system (L)** — time-weighted, so a
  long queue that lasts one minute counts less than a short queue that lasts an hour.
* **Utilisation** — busy doctor time divided by (number of doctors × run length).
* **Compliance** — share of patients of that severity who started treatment inside the
  target.
* **Throughput** — treated patients per hour.
* **Abandonment rate** — share of patients who left before treatment (optional rule).

---

## 3. Tools used

| Tool | Version | Role in the project |
|---|---|---|
| Python 3 | 3.x | Language for the model, the analysis and the GUI |
| SimPy | 4.1.2 | Discrete-event simulation engine: processes, timeouts, events, resource waiting |
| CustomTkinter | 6.0.0 | Modern-looking desktop interface (sliders, cards, tables) |
| Matplotlib | 3.6+ | The two live charts (queue by severity, cumulative average wait) |
| NumPy | 1.23+ | Numeric support under Matplotlib |
| `random.Random` | standard library | Seeded random numbers: exponential arrivals, severities, service times |
| `dataclasses` / `enum` | standard library | Clean input configuration and patient/doctor states |
| `argparse` | standard library | Console options (`--cli`, `--doctors`, `--lambda-rate`, `--hours`, `--seed`) |

Why SimPy: the ER is a discrete-event system. Nothing changes between events. SimPy
models exactly that: a clock jumps from event to event (arrival, start of treatment,
end of treatment, abandonment). A time-step simulation would waste time on quiet
minutes and could miss two events in the same minute. SimPy also handles the waiting
room naturally: idle doctors sleep on an event and wake when a patient arrives.

Why a GUI on top of a batch engine: the engine runs the whole 8 h in a fraction of a
second and records a timeline. The interface then plays this timeline back, so the
animation can be paused, restarted and sped up without changing the statistics. The
figures on screen are the final figures, not a running approximation that drifts.

---

## 4. Method

### 4.1 Discrete-event simulation

The simulation keeps a list of pending events ordered by time. It repeats: take the
earliest event, move the clock to it, change the state, schedule the next events. The
events are:

* **arrival** — schedule the next arrival, draw severity and service time, join a queue;
* **start of treatment** — a free doctor takes the highest-priority patient;
* **end of treatment** — free the doctor, record the wait, wake the doctor for the next patient;
* **abandonment** — a mild patient leaves if the optional rule is active.

### 4.2 Time-weighted averages

Queue length changes only at events. The model integrates it: at each clock move it adds
(duration × current queue length). Division by the run length gives the true
time-average, not an average of samples. This also makes Little's law hold:
L = λ · W and Lq = λ · Wq, which is a second, independent check of the results.

### 4.3 Replications and confidence intervals

One 8 h run is one sample. All comparison figures in this report come from **10
independent replications** with seeds 42 to 51, and the validation uses 72 h runs. The
confidence interval is the normal approximation:

mean ± 1.96 · s / √n

A difference smaller than this interval is not a real difference.

### 4.4 Validation against theory

To compare with theory the model must be a pure M/M/c queue. The simulator therefore has
a mode that (a) disables priority (FIFO) and (b) gives every patient the same exponential
service with mean 6.6 min. Then λ, μ and c have the textbook meaning and Erlang C gives
exact values for Wq, Lq, P(wait) and W.

---

## 5. Why we used the Poisson distribution

### 5.1 The assumption

Patients do not book a time. They arrive independently, and the chance of an arrival in
the next minute does not depend on how long the ER has been quiet. This is the textbook
description of a **Poisson process**:

* arrivals in disjoint time intervals are independent;
* the number of arrivals in an interval of length t is Poisson with mean λt;
* the time between two arrivals is exponential with mean 1/λ.

So the Poisson distribution describes *counts* (how many patients in an hour) and the
exponential distribution describes *gaps* (minutes until the next patient). The program
draws gaps directly with `rng.expovariate(1/mean_interarrival)`.

### 5.2 Why it is the right choice here

1. **It matches reality for walk-in demand.** An ER has no appointment schedule. Each
   patient decides to come on his own. A large number of independent, rare decisions
   produces a Poisson count.
2. **It is the standard model in the course.** Queueing theory is built on it, so the
   same assumptions let us compare the simulation with exact formulas. If we used a
   different arrival law, the M/M/c check would be impossible.
3. **It is memoryless, and that keeps the model simple and honest.** The memoryless
   property means the state of the system is fully described by the number of patients
   waiting and the number being treated. We do not need to know when each patient
   arrived to predict the future. The same holds for exponential service times. Without
   this property we would need to store the age of every patient.
4. **It makes the load calculation exact.** With Poisson arrivals, ρ = λ/(cμ) is not an
   approximation but the true long-run fraction of busy time — which is exactly what the
   utilisation counter measures.
5. **It lets us superpose streams.** If the three severity classes each arrive as a
   Poisson process, their sum is again Poisson. We can therefore draw all arrivals from
   one process (λ = 18) and then split them by the 10/30/60 mix.
6. **It is the "worst case" in one useful sense.** Exponential service has a high
   variability (coefficient of variation 1). Real treatment times are often less
   variable. A model with exponential service therefore tends to overstate queues
   rather than hide them, which is the safe direction for a safety-critical system.

### 5.3 What this choice costs

The Poisson assumption is strict: it forbids rush hours, batched arrivals (one ambulance
with three patients), seasonality (Friday night) and appointments. The model has no
time-varying λ. Section 9 lists this as a limitation.

---

## 6. Findings

### 6.1 The four scenarios

10 replications, 8 h each, λ = 18/h, 3 doctors, seed base 42. Wq is the average wait in
minutes; C≤15, U≤45, M≤90 are the shares seen within the targets.

<!-- BEGIN scenarios -->
| Scenario | Arrived | Treated | Wq | Critical | Urgent | Mild | Util % | C≤15 % | Max queue |
|---|---|---|---|---|---|---|---|---|---|
| A. FIFO, no priority | 142 | 140 | 2.6 | 2.7 | 2.8 | 2.5 | 64.2 | 93.4 | 6 |
| B. Priority triage | 142 | 140 | 2.8 | **1.2** | 1.6 | 3.8 | 64.1 | **96.8** | 7 |
| C. Fast-track lane | 142 | 135 | 17.8 | 2.4 | 4.3 | 26.5 | 62.1 | 93.2 | 13 |
| D. Priority + 1 doctor | 142 | 141 | **0.6** | **0.4** | 0.5 | 0.7 | 48.2 | **97.4** | 4 |
<!-- END scenarios -->

![Average waiting time per severity in the four scenarios](report_assets/fig1_scenarios.png)

*Figure 1 — Average wait per severity. Priority triage (B) protects critical patients; the fast-track lane (C) leaves mild patients waiting 26.5 min.*

Reading the table:

* **Priority triage more than halves the critical wait** (2.7 → 1.2 min) and raises
  compliance from 93.4 % to 96.8 %. The price is paid by mild patients: their wait rises
  from 2.5 to 3.8 min. That trade is the whole point of triage.
* **The fast-track lane fails at this load.** With only three doctors, one doctor is
  reserved for mild patients and two must cover 40 % of the demand (critical + urgent).
  The mild queue explodes to 26.5 min and 10 % of mild patients miss the 90 min target.
  A fast-track lane needs spare capacity; it is not free.
* **One extra doctor beats every reorganisation.** Scenario D cuts every wait to under
  one minute and still leaves 48 % idle capacity. At ρ = 0.66 the ER is already
  comfortable; the extra doctor turns a good service into an excellent one, at a cost.

### 6.2 How many doctors are needed

Priority triage, 24 h runs, 10 replications. Criterion: at least 95 % of critical
patients treated within 15 min.

<!-- BEGIN doctors -->
| c | ρ at λ = 18 | Critical wait (min) | C≤15 % | Util % |
|---|---|---|---|---|
| 1 | 1.98 | 14.55 | 65.3 | 99.2 |
| 2 | 0.99 | 3.94 | 94.8 | 95.0 |
| 3 | 0.66 | 1.33 | 98.7 | 67.4 |
| 4 | 0.49 | 0.42 | 98.9 | 50.6 |
| 5 | 0.40 | 0.09 | 98.9 | 40.5 |
| 6 | 0.33 | 0.03 | 98.9 | 33.7 |
| 7 | 0.28 | 0.00 | 98.9 | 28.9 |
| 8 | 0.25 | 0.00 | 98.9 | 25.3 |
<!-- END doctors -->

![Critical wait against the number of doctors](report_assets/fig2_doctors.png)

*Figure 2 — Critical average wait against the number of doctors, for three arrival rates. The curve is steep below three doctors and flat above it.*

**Answer: three doctors.** Two doctors come close (94.8 %) but miss the 95 % target, and
they run at 95 % utilisation — one absence or one busy hour and the queue explodes.
Three doctors give 98.7 % compliance with a comfortable 67 % load. A fourth doctor adds
almost nothing to critical care and drops utilisation to 51 %.

The same sweep at a higher load:

<!-- BEGIN doctors-summary -->
| λ (patients/h) | ρ with c = 3 | Smallest c for 95 % | Critical wait at that c |
|---|---|---|---|
| 18 | 0.66 | 3 | 1.33 min (98.7 %) |
| 24 | 0.88 | 3 | 2.05 min (98.2 %) |
| 30 | 1.10 | 3 | 2.77 min (98.0 %) |
<!-- END doctors-summary -->

Priority triage is strong: critical patients stay under 3 min even when the ER is
overloaded. But at λ = 30 the *overall* average wait is 104 min, because the queue of
mild patients grows without limit (ρ > 1). A good critical wait does not mean a healthy
ER.

### 6.3 Validation against M/M/c theory

FIFO, identical exponential service, 72 h runs, 10 replications, 95 % interval on Wq.

<!-- BEGIN validation -->
| Case | ρ | Wq sim | ±95 % | Wq theory | Error | Lq sim | Lq theory | P(wait) sim | P(wait) theory |
|---|---|---|---|---|---|---|---|---|---|
| c=3, λ=18 | 0.660 | 3.23 | 0.57 | 2.82 | +14.6 % | 0.983 | 0.845 | 0.459 | 0.435 |
| c=3, λ=22 | 0.807 | 9.05 | 2.24 | 7.49 | +20.8 % | 3.365 | 2.746 | 0.680 | 0.658 |
| c=2, λ=12 | 0.660 | 6.15 | 0.97 | 5.09 | +20.8 % | 1.251 | 1.019 | 0.556 | 0.525 |
<!-- END validation -->

![Simulated average wait against M/M/c theory](report_assets/fig3_validation.png)

*Figure 3 — Simulated average wait (bar with 95 % interval) against the exact M/M/c value. The bars follow theory and the interval covers it in two of the three cases.*

The simulated means follow the theoretical curve in the right order and with the right
magnitude: more load means a longer wait, and a lower c at the same ρ means a longer
wait. The interval contains the theoretical value in two of the three cases. In all
three cases the simulated wait is 15–20 % above theory. That bias is consistent in sign,
so it is not only noise; §9 treats it as an open point to check.

### 6.4 What happens when mild patients give up

Overloaded ER (λ = 30/h, c = 3, 24 h, 10 replications):

<!-- BEGIN abandonment -->
| Rule | Mild wait | Abandonment | Max queue | Treated |
|---|---|---|---|---|
| Never leave | 200.7 min | 0 % | 126 | 607 |
| Leave after 30 min | 13.9 min | 19.1 % | 22 | 580 |
| Leave after 60 min | 33.2 min | 16.0 % | 32 | 595 |
<!-- END abandonment -->

Abandonment is a safety valve. It shortens the visible queue a lot and slightly reduces
the number treated, because the patients who leave would have used doctor time. The
model shows the trade but cannot say whether that loss is acceptable — that is a
management decision.

### 6.5 The GUI

The dashboard shows the waiting room (one dot per waiting patient), one card per doctor
with his current patient, the indicators, and two charts: queue length by severity and
cumulative average wait. Sliders change λ, c, the run length, the severity mix and the
playback speed. A "Compare runs & answers" card saves results, compares the four options
at the current load, and searches for the number of doctors that reaches the 95 %
target. The run starts only when the user presses Start (or Restart). A later change of
a setting marks the run as old; the new settings apply at the next Start.

---

## 7. Answers to the course questions

| Question | Answer at the given data (λ = 18/h, c = 3, priority) |
|---|---|
| Average wait for critical patients | **1.2 min** over 10 × 8 h runs (1.33 min over 24 h runs) |
| How many doctors are needed | **3.** Two give 94.8 % compliance, just below the 95 % target |
| Add a doctor, or a fast-track lane? | **Add a doctor.** A fourth doctor cuts the critical wait to 0.4 min; a fast-track lane with only three doctors makes mild patients wait 26.5 min |
| Utilisation | **64 %** with 3 doctors, 48 % with 4 |
| Critical patients treated within 15 min | **96.8 %** (8 h runs), 98.7 % (24 h runs) |

---

## 8. Relevance to the course

The project exercises the whole chain of a simulation study:

* **System identification** — discrete, dynamic, stochastic, with queues and priorities.
* **Model construction** — entities (patient, doctor), events, resources, state variables,
  and a clear rule for each transition.
* **Random number generation** — one seeded generator, exponential variates, the same
  seed giving the same run (reproducibility).
* **Input modelling** — Poisson arrivals, exponential service, a discrete severity
  distribution; the assumptions stated and justified.
* **Performance evaluation** — Wq, W, Lq, L, utilisation, percentiles, throughput.
* **Result analysis** — replications, confidence intervals, comparison of alternatives.
* **Validation** — comparison with exact M/M/c results, plus Little's law as a
  consistency check.
* **Sensitivity analysis** — λ from 18 to 30, c from 1 to 8, the four scenarios.
* **Decision support** — the output is a recommendation with a cost (doctors) and a
  benefit (waiting time, compliance).

---

## 9. Gaps and limitations

**Model scope**

1. **One station only.** Real patients also see a triage nurse, a laboratory, imaging and
   admission. Each of these is a queue. The model stops at "treatment finished".
2. **No walking, no beds, no equipment.** The only limited resource is the doctor.
3. **All doctors are identical.** No junior/senior difference, no speciality, no shift
   change, no breaks, no absence.
4. **Triage is instant and always correct.** Mis-triage, which is a real safety issue, is
   not modelled.
5. **No reneging except the optional mild rule.** In reality patients of every severity
   leave, and they leave more often when the wait is long (state-dependent behaviour).
6. **No batching.** One ambulance with three patients, or a mass-casualty event, would
   break the Poisson assumption.
7. **λ is constant.** No day/night pattern, no weekend peak, no season.
8. **Non-preemptive priority only.** A doctor never stops a mild treatment to take a
   critical patient. Real ERs sometimes do.
9. **No cost model.** "Add a doctor" is compared on waiting time only. A salary per hour
   against minutes saved would turn the result into a real recommendation.

**Statistical limits**

10. **The 8 h default is too short for stable averages.** A run starts empty, so the
    first hour is not typical, and patients still waiting at the end are not counted in
    the averages. This biases short runs, especially at high load. The report therefore
    uses 24 h and 72 h runs; the GUI uses 8 h for speed.
11. **Compliance counts all arrivals, not only treated patients.** A patient still
    waiting when the run ends counts as "not seen within target", so compliance never
    reaches 100 % even with eight doctors (it stops near 99 %). This makes the indicator
    slightly pessimistic and makes the 95 % criterion a little harder.
12. **Ten replications are few.** The intervals are wide (e.g. ±2.24 min on a 9 min
    mean). More replications would sharpen the comparison between scenarios.
13. **The 15–20 % gap against M/M/c is unexplained.** The direction is consistent, which
    suggests a systematic effect (start-up period, or correlation inside one long run
    that makes the confidence interval too narrow) rather than pure chance. Until it is
    explained, the simulator should be read as *slightly pessimistic* on waiting times,
    not as an exact match to theory.
14. **One run per replication for the scenario table.** The 8 h scenario runs are
    aggregated over 10 replications, but the per-severity percentiles come from pooled
    patients, not from a proper batch-means analysis.
15. **Warm-up is not removed.** No data is discarded at the start of a run.

**Software limits**

16. **The GUI plays a recording.** The simulation finishes before the animation starts.
    It is a visualisation of a run, not a live model that reacts to events as they
    happen. This is a deliberate choice for speed and consistency, but it means the user
    cannot intervene during a run.
17. **The comparison table keeps only the last five saved runs,** and the saved results
    are lost when the application closes.
18. **No export of a full run from the GUI.** The dashboard can export the saved
    comparison rows to CSV (label, average wait, critical wait, utilisation and
    critical compliance). It does not save the full result of one run, such as the
    waits of each single patient. The report tables are exported to CSV by the
    build command (`results/*.csv`), and `experiments.py --csv DIR` exports them too.
19. **Single machine, single process.** No parallel replications and no distributed runs.
20. **Only three severity levels and one severity mix rule.** The mix is fixed per run;
    it cannot change during the day.

---

## 10. Possible improvements

1. Add a warm-up period and use the method of independent replications with a fixed
   number of arrivals, then re-check the M/M/c gap.
2. Replace exponential service with a log-normal or empirical distribution and measure
   the sensitivity of the results to that choice.
3. Add a time-varying arrival rate (piecewise λ per hour) to model the evening peak.
4. Add a second station (triage or imaging) and study the two-stage queue.
5. Add a cost per doctor-hour and a cost per minute of critical waiting, then optimise.
6. Add preemption for critical patients and compare it with the current rule.

---

## 11. How to run the project

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python main.py                    # dashboard
.venv/bin/python main.py --cli              # one run in the terminal
.venv/bin/python experiments.py --reps 10   # scenario table + validation
.venv/bin/python experiments.py --csv results   # also export the report tables to CSV
.venv/bin/python build_report.py            # run experiments, CSV, charts, tables, PDF
```

`build_report.py` is the one command for the report. It runs the experiments,
writes the four tables to `results/*.csv`, draws the charts from those files,
puts the tables into `REPORT.md`, and makes `REPORT.pdf`. It takes a minute or
two. `--from-csv` rebuilds the charts, the tables and the PDF from the CSV files
that are already there. The data tables in `REPORT.md` sit between
`<!-- BEGIN name -->` and `<!-- END name -->` markers; the build command
rewrites them, so do not edit them by hand.

Options: `--scenario {fifo,priority,fast_track}`, `--doctors`, `--lambda-rate`,
`--hours`, `--seed`, `--abandon-after`.
