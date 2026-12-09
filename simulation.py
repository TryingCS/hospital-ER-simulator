"""Discrete-event model of a hospital emergency room, built on SimPy.

Events handled by the model
    * patient arrival            (Poisson process)
    * start of treatment         (highest-priority waiting patient)
    * end of treatment           (exponential service time)
    * patient giving up          (optional abandonment of mild patients)

The doctor allocation is non-preemptive: a doctor always finishes the patient
being treated, and only then picks the next patient by severity, FIFO inside a
severity level.
"""

from __future__ import annotations

import random
from collections import deque

import simpy

from config import SCENARIO_FAST_TRACK, SCENARIO_FIFO, SimulationConfig
from doctor import ROLE_FAST_TRACK, ROLE_GENERAL, Doctor, DoctorState
from patient import CRITICAL, MILD, SEVERITIES, URGENT, Patient, PatientState

# Minimum simulated-time gap (minutes) between two recorded GUI frames.
FRAME_MIN_GAP = 0.05


class EmergencyRoom:
    """One replication of the emergency room simulation."""

    def __init__(self, config: SimulationConfig):
        self.config = config
        self.env = simpy.Environment()
        self.rng = random.Random(config.seed)

        self.time = 0.0
        self.patients: list[Patient] = []
        self.queues: dict[int, deque] = {severity: deque() for severity in SEVERITIES}
        self.doctors = self._create_doctors()
        self.fast_track_enabled = any(doctor.role == ROLE_FAST_TRACK for doctor in self.doctors)

        # Time-weighted integrals, used for the average queue / system length.
        self.last_sample_time = 0.0
        self.queue_area = 0.0
        self.system_area = 0.0
        self.max_queue_length = 0
        self.max_system_length = 0

        # Running counters so that every recorded frame is O(1) to build.
        self.treated_count = 0
        self.abandoned_count = 0
        self.arrived_by_severity = {severity: 0 for severity in SEVERITIES}
        self.wait_sum = 0.0
        self.wait_count = 0
        self.wait_sum_by_severity = {severity: 0.0 for severity in SEVERITIES}
        self.wait_count_by_severity = {severity: 0 for severity in SEVERITIES}
        self.within_by_severity = {severity: 0 for severity in SEVERITIES}

        self.timeline: list[dict] = []
        self._last_frame_time = -1.0

    # ------------------------------------------------------------------ setup
    def _create_doctors(self) -> list[Doctor]:
        count = max(1, int(self.config.num_doctors))
        fast_track = 1 if (self.config.scenario == SCENARIO_FAST_TRACK and count >= 2) else 0
        doctors = []
        for index in range(count):
            role = ROLE_FAST_TRACK if index >= count - fast_track else ROLE_GENERAL
            doctors.append(Doctor(doctor_id=index + 1, role=role))
        return doctors

    # ------------------------------------------------------------- main loop
    def run(self) -> "EmergencyRoom":
        self.env.process(self._arrival_process())
        for doctor in self.doctors:
            self.env.process(self._doctor_process(doctor))
        self.env.run(until=self.config.duration_minutes)
        self._advance(self.config.duration_minutes)
        self._record_frame(force=True)
        return self

    # --------------------------------------------------------------- events
    def _arrival_process(self):
        env = self.env
        probabilities = self.config.probabilities
        weights = [probabilities[severity] for severity in SEVERITIES]
        mean_interarrival = 60.0 / max(self.config.arrival_rate, 1e-6)

        while True:
            yield env.timeout(self.rng.expovariate(1.0 / mean_interarrival))

            self._advance(env.now)
            severity = self.rng.choices(SEVERITIES, weights=weights)[0]
            service_mean = self.config.service_mean(severity)
            patient = Patient(
                patient_id=len(self.patients) + 1,
                arrival_time=env.now,
                severity=severity,
                service_time=self.rng.expovariate(1.0 / service_mean),
                state=PatientState.WAITING,
            )
            self.patients.append(patient)
            self.queues[severity].append(patient)
            self.arrived_by_severity[severity] += 1

            # Patients still in the emergency room at the end also count.
            self.max_queue_length = max(self.max_queue_length, self.total_queue)
            self.max_system_length = max(self.max_system_length, self.total_in_system)

            if self.config.abandon_after and severity == MILD:
                env.process(self._abandon_watch(patient))

            self._wake_idle_doctors()
            self._record_frame()

    def _doctor_process(self, doctor: Doctor):
        env = self.env
        while True:
            self._advance(env.now)
            patient = self._next_patient(doctor)

            if patient is None:
                doctor.state = DoctorState.IDLE
                doctor.wake_event = env.event()
                self._record_frame()
                yield doctor.wake_event
                doctor.wake_event = None
                continue

            # ---- start of treatment --------------------------------------
            doctor.state = DoctorState.BUSY
            doctor.current_patient = patient
            doctor.treatment_start = env.now
            patient.state = PatientState.IN_TREATMENT
            patient.treatment_start = env.now
            patient.doctor_id = doctor.doctor_id
            self._record_frame()

            # ---- end of treatment (exponential service time) -------------
            yield env.timeout(patient.service_time)
            self._advance(env.now)

            patient.state = PatientState.TREATED
            patient.exit_time = env.now
            doctor.busy_time += patient.service_time
            doctor.treated += 1
            doctor.state = DoctorState.IDLE
            doctor.current_patient = None
            doctor.treatment_start = None

            # Waiting-time indicators are updated on completion, so a live frame
            # always describes finished patients exactly like the final report.
            wait = patient.waiting_time()
            self.wait_sum += wait
            self.wait_count += 1
            self.wait_sum_by_severity[patient.severity] += wait
            self.wait_count_by_severity[patient.severity] += 1
            if wait <= self.config.thresholds.get(patient.severity, 0.0):
                self.within_by_severity[patient.severity] += 1
            self.treated_count += 1
            self._record_frame(force=True)

    def _abandon_watch(self, patient: Patient):
        """Mild patients give up after ``abandon_after`` minutes of waiting."""
        yield self.env.timeout(self.config.abandon_after)
        if patient.state is not PatientState.WAITING:
            return
        self._advance(self.env.now)
        queue = self.queues[patient.severity]
        try:
            queue.remove(patient)
        except ValueError:
            return
        patient.state = PatientState.ABANDONED
        patient.exit_time = self.env.now
        self.abandoned_count += 1
        self._record_frame(force=True)

    # ------------------------------------------------------------ selection
    def _allowed_severities(self, doctor: Doctor) -> tuple[int, ...]:
        if self.config.scenario == SCENARIO_FAST_TRACK and self.fast_track_enabled:
            if doctor.role == ROLE_FAST_TRACK:
                return (MILD,)
            return (CRITICAL, URGENT)
        return (CRITICAL, URGENT, MILD)

    def _next_patient(self, doctor: Doctor) -> Patient | None:
        """Pick the next patient for ``doctor`` (priority, FIFO inside a level)."""
        if self.config.scenario == SCENARIO_FIFO:
            # No priority at all: the earliest arrival is served first.
            best_severity = None
            best_arrival = None
            for severity in SEVERITIES:
                queue = self.queues[severity]
                if not queue:
                    continue
                if best_arrival is None or queue[0].arrival_time < best_arrival:
                    best_arrival = queue[0].arrival_time
                    best_severity = severity
            if best_severity is None:
                return None
            return self.queues[best_severity].popleft()

        for severity in self._allowed_severities(doctor):
            queue = self.queues[severity]
            if queue:
                return queue.popleft()
        return None

    def _wake_idle_doctors(self):
        """Tell every doctor sleeping in the waiting room that a patient came in."""
        for doctor in self.doctors:
            event = doctor.wake_event
            if event is not None and not event.triggered:
                event.succeed()

    # -------------------------------------------------------------- helpers
    @property
    def total_queue(self) -> int:
        return sum(len(queue) for queue in self.queues.values())

    @property
    def total_in_treatment(self) -> int:
        return sum(1 for doctor in self.doctors if doctor.is_busy)

    @property
    def total_in_system(self) -> int:
        return self.total_queue + self.total_in_treatment

    def _advance(self, t: float):
        """Move the clock to ``t``, integrating queue and system area first."""
        dt = t - self.last_sample_time
        if dt > 0:
            self.queue_area += dt * self.total_queue
            self.system_area += dt * self.total_in_system
        self.last_sample_time = t
        self.time = t

    def _record_frame(self, force: bool = False):
        if not self.config.record_timeline:
            return
        if not force and self.timeline and self.time - self._last_frame_time < FRAME_MIN_GAP:
            return

        elapsed = max(self.time, 1e-9)
        frame = {
            "time": self.time,
            "queue": {severity: len(self.queues[severity]) for severity in SEVERITIES},
            "waiting": self.total_queue,
            "in_treatment": self.total_in_treatment,
            "doctors": [
                {
                    "id": doctor.doctor_id,
                    "role": doctor.role,
                    "busy": doctor.is_busy,
                    "severity": doctor.current_patient.severity if doctor.current_patient else None,
                    "elapsed": (self.time - doctor.treatment_start)
                    if doctor.treatment_start is not None
                    else 0.0,
                    "treated": doctor.treated,
                }
                for doctor in self.doctors
            ],
            "arrived": len(self.patients),
            "treated": self.treated_count,
            "abandoned": self.abandoned_count,
            "avg_wait": self.wait_sum / self.wait_count if self.wait_count else 0.0,
            "avg_wait_by_severity": {
                severity: (
                    self.wait_sum_by_severity[severity] / self.wait_count_by_severity[severity]
                    if self.wait_count_by_severity[severity]
                    else 0.0
                )
                for severity in SEVERITIES
            },
            "arrived_by_severity": dict(self.arrived_by_severity),
            "within_by_severity": dict(self.within_by_severity),
            "utilisation": sum(d.busy_time for d in self.doctors) / (len(self.doctors) * elapsed),
            "max_queue": self.max_queue_length,
        }
        self.timeline.append(frame)
        self._last_frame_time = self.time


def run_simulation(config: SimulationConfig):
    """Convenience helper: run one replication and compute its results."""
    from statistics import build_result

    return build_result(EmergencyRoom(config).run())
