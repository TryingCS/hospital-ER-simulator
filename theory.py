"""Analytical M/M/c formulas, used to validate the simulation.

With priority disabled and one service distribution for every patient, the
emergency room is exactly an M/M/c queue: Poisson arrivals (rate lambda),
exponential service (rate mu) and c identical doctors.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class MMCMetrics:
    arrival_rate: float          # lambda, patients/hour
    service_rate: float          # mu per doctor, patients/hour
    servers: int                 # c
    offered_load: float          # a = lambda / mu (erlangs)
    utilisation: float           # rho = a / c
    stable: bool
    p0: float                    # probability the system is empty
    p_wait: float                # probability an arrival has to wait
    lq: float                    # mean number waiting
    l: float                     # mean number in system
    wq_minutes: float            # mean waiting time
    w_minutes: float             # mean time in system

    def as_rows(self) -> list[tuple[str, str]]:
        return [
            ("Traffic intensity rho", f"{self.utilisation:.4f}"),
            ("P(wait)", f"{self.p_wait:.4f}"),
            ("Lq (queue length)", f"{self.lq:.3f}"),
            ("L (in system)", f"{self.l:.3f}"),
            ("Wq (min)", f"{self.wq_minutes:.3f}"),
            ("W (min)", f"{self.w_minutes:.3f}"),
        ]


def mmc_metrics(arrival_rate: float, service_rate: float, servers: int) -> MMCMetrics:
    """Exact M/M/c performance measures (Erlang C)."""
    lam = float(arrival_rate)
    mu = float(service_rate)
    c = int(servers)
    if c < 1:
        raise ValueError("servers must be >= 1")
    if mu <= 0:
        raise ValueError("service_rate must be > 0")
    if lam < 0:
        raise ValueError("arrival_rate must be >= 0")

    a = lam / mu
    rho = a / c

    if rho >= 1.0:
        return MMCMetrics(
            arrival_rate=lam,
            service_rate=mu,
            servers=c,
            offered_load=a,
            utilisation=rho,
            stable=False,
            p0=0.0,
            p_wait=1.0,
            lq=math.inf,
            l=math.inf,
            wq_minutes=math.inf,
            w_minutes=math.inf,
        )

    partial = sum(a**k / math.factorial(k) for k in range(c))
    tail = (a**c) / (math.factorial(c) * (1.0 - rho))
    p0 = 1.0 / (partial + tail)
    p_wait = tail * p0
    lq = p_wait * rho / (1.0 - rho)
    wq_hours = lq / lam if lam > 0 else 0.0

    return MMCMetrics(
        arrival_rate=lam,
        service_rate=mu,
        servers=c,
        offered_load=a,
        utilisation=rho,
        stable=True,
        p0=p0,
        p_wait=p_wait,
        lq=lq,
        l= lq + a,
        wq_minutes=wq_hours * 60.0,
        w_minutes=wq_hours * 60.0 + 1.0 / mu * 60.0,
    )
