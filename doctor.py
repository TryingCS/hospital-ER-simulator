"""Doctor entity: a finite-state server (idle / busy)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from patient import Patient

ROLE_GENERAL = "general"
ROLE_FAST_TRACK = "fast_track"

ROLE_LABELS = {ROLE_GENERAL: "General", ROLE_FAST_TRACK: "Fast-track"}


class DoctorState(str, Enum):
    IDLE = "idle"
    BUSY = "busy"


@dataclass
class Doctor:
    doctor_id: int
    role: str = ROLE_GENERAL
    state: DoctorState = DoctorState.IDLE
    current_patient: Patient | None = None
    busy_time: float = 0.0       # minutes spent treating patients
    treated: int = 0
    treatment_start: float | None = None
    wake_event: object | None = field(default=None, repr=False, compare=False)

    @property
    def is_busy(self) -> bool:
        return self.state is DoctorState.BUSY

    def idle_time(self, duration_minutes: float) -> float:
        return max(0.0, duration_minutes - self.busy_time)

    def utilisation(self, duration_minutes: float) -> float:
        """Fraction of the simulation during which this doctor was busy."""
        if duration_minutes <= 0:
            return 0.0
        return self.busy_time / duration_minutes

    @property
    def label(self) -> str:
        return f"Doctor {self.doctor_id}"
