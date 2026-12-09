"""Default parameters for the emergency room simulator."""

from __future__ import annotations

from dataclasses import dataclass, field

from patient import CRITICAL, MILD, SEVERITIES, URGENT

SCENARIO_FIFO = "fifo"
SCENARIO_PRIORITY = "priority"
SCENARIO_FAST_TRACK = "fast_track"

SCENARIO_LABELS = {
    SCENARIO_FIFO: "FIFO (no priority)",
    SCENARIO_PRIORITY: "Priority triage",
    SCENARIO_FAST_TRACK: "Fast-track lane",
}

# Target waiting times used for the compliance indicators (minutes).
DEFAULT_THRESHOLDS = {CRITICAL: 15.0, URGENT: 45.0, MILD: 90.0}


@dataclass
class SimulationConfig:
    """All inputs of one simulation run.

    Times are in minutes, arrival and service rates are per hour.
    """

    arrival_rate: float = 18.0            # lambda, patients/hour
    num_doctors: int = 3                  # c
    duration_hours: float = 8.0

    critical_prob: float = 0.10
    urgent_prob: float = 0.30
    mild_prob: float = 0.60

    critical_service_mean: float = 12.0   # minutes
    urgent_service_mean: float = 8.0
    mild_service_mean: float = 5.0

    seed: int = 42
    scenario: str = SCENARIO_PRIORITY

    # Use the weighted mean service time for every severity. This turns the
    # model into a plain M/M/c queue, which is how theory.py validates it.
    homogeneous_service: bool = False

    # Mild patients leave if they wait longer than this (minutes); None = never.
    abandon_after: float | None = None

    # Store the state timeline needed by the GUI playback (off for batch runs).
    record_timeline: bool = True

    thresholds: dict = field(default_factory=lambda: dict(DEFAULT_THRESHOLDS))

    # ------------------------------------------------------------------ helpers
    @property
    def duration_minutes(self) -> float:
        return max(1.0, self.duration_hours * 60.0)

    def service_mean(self, severity: int) -> float:
        if self.homogeneous_service:
            return self.mean_service_time
        return {
            CRITICAL: self.critical_service_mean,
            URGENT: self.urgent_service_mean,
            MILD: self.mild_service_mean,
        }[severity]

    @property
    def probabilities(self) -> dict[int, float]:
        """Severity probabilities, normalised so that they sum to 1."""
        raw = {CRITICAL: self.critical_prob, URGENT: self.urgent_prob, MILD: self.mild_prob}
        total = sum(max(0.0, v) for v in raw.values())
        if total <= 0:
            return {severity: 1.0 / len(SEVERITIES) for severity in SEVERITIES}
        return {severity: max(0.0, raw[severity]) / total for severity in SEVERITIES}

    @property
    def mean_service_time(self) -> float:
        """E[S] in minutes, weighted by the severity mix."""
        probs = self.probabilities
        per_severity = {
            CRITICAL: self.critical_service_mean,
            URGENT: self.urgent_service_mean,
            MILD: self.mild_service_mean,
        }
        return sum(probs[severity] * per_severity[severity] for severity in SEVERITIES)

    @property
    def service_rate_per_hour(self) -> float:
        """mu in patients/hour for one doctor (based on E[S])."""
        return 60.0 / max(self.mean_service_time, 1e-9)

    @property
    def traffic_intensity(self) -> float:
        """rho = lambda / (c * mu). Stable when rho < 1."""
        return self.arrival_rate / (max(self.num_doctors, 1) * self.service_rate_per_hour)

    @property
    def is_stable(self) -> bool:
        return self.traffic_intensity < 1.0
