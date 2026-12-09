"""Performance indicators computed from a finished simulation run."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from config import SimulationConfig
from patient import SEVERITIES, SEVERITY_LABELS, PatientState


# --------------------------------------------------------------------------- #
# small numeric helpers (stdlib statistics is shadowed by this module's name)
# --------------------------------------------------------------------------- #
def mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def stdev(values) -> float:
    values = list(values)
    n = len(values)
    if n < 2:
        return 0.0
    avg = sum(values) / n
    return math.sqrt(sum((v - avg) ** 2 for v in values) / (n - 1))


def mean_ci(values, z: float = 1.96) -> tuple[float, float]:
    """Mean and half-width of a normal-approximation confidence interval."""
    values = list(values)
    if not values:
        return 0.0, 0.0
    avg = mean(values)
    if len(values) < 2:
        return avg, 0.0
    return avg, z * stdev(values) / math.sqrt(len(values))


def percentile(values, q: float) -> float:
    """Linear-interpolation percentile, q in [0, 1]."""
    values = sorted(values)
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(values) - 1)
    fraction = position - low
    return values[low] + (values[high] - values[low]) * fraction


# --------------------------------------------------------------------------- #
# result structures
# --------------------------------------------------------------------------- #
@dataclass
class SeverityStats:
    severity: int
    arrived: int
    treated: int
    abandoned: int
    avg_wait: float
    max_wait: float
    p95_wait: float
    avg_time_in_system: float
    target_minutes: float
    compliance_pct: float

    @property
    def label(self) -> str:
        return SEVERITY_LABELS[self.severity]


@dataclass
class SimulationResult:
    scenario: str
    duration_minutes: float
    num_doctors: int
    arrival_rate: float
    total_arrived: int
    total_treated: int
    total_abandoned: int
    total_waiting: int
    avg_wait: float
    max_wait: float
    p95_wait: float
    avg_time_in_system: float
    avg_queue_length: float
    avg_system_length: float
    max_queue_length: float
    utilisation: float
    utilisation_per_doctor: list[float] = field(default_factory=list)
    by_severity: dict[int, SeverityStats] = field(default_factory=dict)
    abandonment_rate: float = 0.0
    p_wait: float = 0.0
    total_in_treatment: int = 0

    @property
    def throughput_per_hour(self) -> float:
        hours = self.duration_minutes / 60.0
        return self.total_treated / hours if hours > 0 else 0.0

    def compliance(self, severity: int) -> float:
        stats = self.by_severity.get(severity)
        return stats.compliance_pct if stats else 0.0

    def summary_lines(self) -> list[str]:
        lines = [
            f"Simulation length       : {self.duration_minutes / 60:.1f} h ({self.num_doctors} doctors, "
            f"lambda = {self.arrival_rate:.1f} patients/h)",
            f"Patients arrived        : {self.total_arrived}",
            f"Patients treated        : {self.total_treated}",
            f"Patients abandoned      : {self.total_abandoned}",
            f"Patients still waiting  : {self.total_waiting}"
            + (f" (+{self.total_in_treatment} in treatment)" if self.total_in_treatment else ""),
            "",
            f"Average waiting time    : {self.avg_wait:6.2f} min",
            f"Maximum waiting time    : {self.max_wait:6.2f} min",
            f"95th percentile wait    : {self.p95_wait:6.2f} min",
            f"Average time in system  : {self.avg_time_in_system:6.2f} min",
            "",
            f"Average queue length    : {self.avg_queue_length:6.2f}",
            f"Average in system       : {self.avg_system_length:6.2f}",
            f"Maximum queue length    : {self.max_queue_length:6.0f}",
            f"Doctor utilisation      : {self.utilisation * 100:6.1f} %",
            "",
        ]
        for severity in SEVERITIES:
            stats = self.by_severity.get(severity)
            if not stats:
                continue
            lines.append(
                f"{stats.label:<8} wait avg {stats.avg_wait:6.2f} min | p95 {stats.p95_wait:6.2f} | "
                f"max {stats.max_wait:6.2f} | <= {stats.target_minutes:3.0f} min: "
                f"{stats.compliance_pct:5.1f}%"
            )
        return lines


# --------------------------------------------------------------------------- #
# computation
# --------------------------------------------------------------------------- #
def build_result(simulation) -> SimulationResult:
    """Compute every indicator from a finished ``EmergencyRoom`` instance."""
    config: SimulationConfig = simulation.config
    duration = max(config.duration_minutes, 1e-9)
    patients = simulation.patients

    treated = [p for p in patients if p.state is PatientState.TREATED]
    abandoned = [p for p in patients if p.state is PatientState.ABANDONED]
    waiting = [p for p in patients if p.state is PatientState.WAITING]
    in_treatment = [p for p in patients if p.state is PatientState.IN_TREATMENT]

    waits = [p.waiting_time() for p in treated]
    system_times = [p.time_in_system() for p in treated]

    by_severity: dict[int, SeverityStats] = {}
    for severity in SEVERITIES:
        sev_patients = [p for p in patients if p.severity == severity]
        sev_treated = [p for p in sev_patients if p.state is PatientState.TREATED]
        sev_waits = [p.waiting_time() for p in sev_treated]
        target = float(config.thresholds.get(severity, 0.0))
        within = sum(1 for p in sev_treated if p.waiting_time() <= target)
        by_severity[severity] = SeverityStats(
            severity=severity,
            arrived=len(sev_patients),
            treated=len(sev_treated),
            abandoned=sum(1 for p in sev_patients if p.state is PatientState.ABANDONED),
            avg_wait=mean(sev_waits),
            max_wait=max(sev_waits) if sev_waits else 0.0,
            p95_wait=percentile(sev_waits, 0.95),
            avg_time_in_system=mean([p.time_in_system() for p in sev_treated]),
            target_minutes=target,
            compliance_pct=(100.0 * within / len(sev_patients)) if sev_patients else 0.0,
        )

    doctor_count = max(len(simulation.doctors), 1)
    per_doctor = [doctor.busy_time / duration for doctor in simulation.doctors]
    utilisation = sum(per_doctor) / doctor_count

    return SimulationResult(
        scenario=config.scenario,
        duration_minutes=config.duration_minutes,
        num_doctors=len(simulation.doctors),
        arrival_rate=config.arrival_rate,
        total_arrived=len(patients),
        total_treated=len(treated),
        total_abandoned=len(abandoned),
        total_waiting=len(waiting),
        total_in_treatment=len(in_treatment),
        avg_wait=mean(waits),
        max_wait=max(waits) if waits else 0.0,
        p95_wait=percentile(waits, 0.95),
        avg_time_in_system=mean(system_times),
        avg_queue_length=simulation.queue_area / duration,
        avg_system_length=simulation.system_area / duration,
        max_queue_length=float(simulation.max_queue_length),
        utilisation=utilisation,
        utilisation_per_doctor=per_doctor,
        by_severity=by_severity,
        abandonment_rate=(len(abandoned) / len(patients)) if patients else 0.0,
        p_wait=(sum(1 for p in treated if p.waiting_time() > 1e-9) / len(treated)) if treated else 0.0,
    )
