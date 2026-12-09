"""Patient entity and the three triage severity levels."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

CRITICAL = 1
URGENT = 2
MILD = 3
SEVERITIES = (CRITICAL, URGENT, MILD)

SEVERITY_LABELS = {CRITICAL: "Critical", URGENT: "Urgent", MILD: "Mild"}
SEVERITY_COLORS = {CRITICAL: "#e5484d", URGENT: "#f76b15", MILD: "#30a46c"}


class PatientState(str, Enum):
    ARRIVED = "arrived"
    WAITING = "waiting"
    IN_TREATMENT = "in_treatment"
    TREATED = "treated"
    ABANDONED = "abandoned"


@dataclass
class Patient:
    """One patient moving through the emergency room."""

    patient_id: int
    arrival_time: float          # minutes
    severity: int                # 1 = critical, 2 = urgent, 3 = mild
    service_time: float          # minutes, drawn at arrival (exponential)
    state: PatientState = PatientState.ARRIVED
    treatment_start: float | None = None
    exit_time: float | None = None
    doctor_id: int | None = None

    @property
    def severity_label(self) -> str:
        return SEVERITY_LABELS[self.severity]

    @property
    def is_waiting(self) -> bool:
        return self.state is PatientState.WAITING

    @property
    def is_treated(self) -> bool:
        return self.state is PatientState.TREATED

    def waiting_time(self) -> float:
        """Minutes spent in the waiting room before a doctor took the patient."""
        if self.treatment_start is not None:
            return self.treatment_start - self.arrival_time
        if self.exit_time is not None:
            return self.exit_time - self.arrival_time
        return 0.0

    def time_in_system(self) -> float:
        """Waiting time + service time."""
        if self.exit_time is None:
            return 0.0
        return self.exit_time - self.arrival_time
