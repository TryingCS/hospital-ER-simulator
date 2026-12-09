"""Scenario comparison and M/M/c validation, printed as tables (console)."""

from __future__ import annotations

import argparse
from dataclasses import replace

from config import (
    SCENARIO_FAST_TRACK,
    SCENARIO_FIFO,
    SCENARIO_PRIORITY,
    SimulationConfig,
)
from patient import CRITICAL, MILD, SEVERITIES, SEVERITY_LABELS, URGENT
from simulation import EmergencyRoom
from statistics import build_result, mean, mean_ci
from theory import mmc_metrics


def run_replications(config: SimulationConfig, reps: int):
    """Run ``reps`` independent replications (different seeds)."""
    results = []
    for index in range(max(1, reps)):
        run_config = replace(config, seed=config.seed + index, record_timeline=False)
        results.append(build_result(EmergencyRoom(run_config).run()))
    return results


# --------------------------------------------------------------------------- #
# scenario comparison
# --------------------------------------------------------------------------- #
def scenario_definitions(base: SimulationConfig) -> list[tuple[str, SimulationConfig]]:
    return [
        ("A. FIFO, no priority", replace(base, scenario=SCENARIO_FIFO)),
        ("B. Priority triage", replace(base, scenario=SCENARIO_PRIORITY)),
        ("C. Fast-track lane", replace(base, scenario=SCENARIO_FAST_TRACK)),
        ("D. Priority + 1 doctor", replace(base, scenario=SCENARIO_PRIORITY,
                                           num_doctors=base.num_doctors + 1)),
    ]


def print_scenario_table(base: SimulationConfig, reps: int) -> list[tuple[str, object]]:
    header = (
        f"{'Scenario':<24}{'Arrived':>8}{'Treated':>8}{'Wq':>8}{'Crit':>8}{'Urgent':>8}"
        f"{'Mild':>8}{'Util%':>8}{'C<=15':>8}{'U<=45':>8}{'M<=90':>8}{'MaxQ':>7}"
    )
    print("\n" + "=" * len(header))
    print(f"SCENARIO COMPARISON   ({reps} replications, {base.duration_hours:.0f} h each, "
          f"lambda = {base.arrival_rate:.0f}/h, {base.num_doctors} doctors)")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    rows = []
    for label, config in scenario_definitions(base):
        results = run_replications(config, reps)
        avg_wait = mean(r.avg_wait for r in results)
        crit = mean(r.by_severity[CRITICAL].avg_wait for r in results)
        urgent = mean(r.by_severity[URGENT].avg_wait for r in results)
        mild = mean(r.by_severity[MILD].avg_wait for r in results)
        util = 100 * mean(r.utilisation for r in results)
        c_ok = mean(r.by_severity[CRITICAL].compliance_pct for r in results)
        u_ok = mean(r.by_severity[URGENT].compliance_pct for r in results)
        m_ok = mean(r.by_severity[MILD].compliance_pct for r in results)
        arrived = mean(r.total_arrived for r in results)
        treated = mean(r.total_treated for r in results)
        maxq = mean(r.max_queue_length for r in results)
        print(
            f"{label:<24}{arrived:>8.0f}{treated:>8.0f}{avg_wait:>8.1f}{crit:>8.1f}"
            f"{urgent:>8.1f}{mild:>8.1f}{util:>8.1f}{c_ok:>8.1f}{u_ok:>8.1f}{m_ok:>8.1f}{maxq:>7.0f}"
        )
        rows.append((label, results))
    print("-" * len(header))
    print("Wq: average waiting time (min).  C<=15 / U<=45 / M<=90: % seen within target.")
    return rows


# --------------------------------------------------------------------------- #
# M/M/c validation
# --------------------------------------------------------------------------- #
def print_validation(reps: int, duration_hours: float = 72.0):
    mean_service = SimulationConfig().mean_service_time
    service_rate = 60.0 / mean_service

    header = (
        f"{'Case':<22}{'rho':>6}{'Wq sim':>9}{'+-95%':>7}{'Wq theo':>9}{'err%':>7}"
        f"{'Lq sim':>9}{'Lq theo':>9}{'Pw sim':>8}{'Pw theo':>8}{'W sim':>8}{'W theo':>8}"
    )
    print("\n" + "=" * len(header))
    print("VALIDATION AGAINST M/M/c THEORY   (FIFO, identical exponential service)")
    print(f"mean service time = {mean_service:.2f} min -> mu = {service_rate:.3f} patients/h, "
          f"{reps} replications of {duration_hours:.0f} h")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    cases = [
        ("light  c=3 lam=18", 18.0, 3),
        ("medium c=3 lam=22", 22.0, 3),
        ("tight  c=2 lam=12", 12.0, 2),
    ]
    for label, lam, doctors in cases:
        config = SimulationConfig(
            arrival_rate=lam,
            num_doctors=doctors,
            duration_hours=duration_hours,
            scenario=SCENARIO_FIFO,
            homogeneous_service=True,
        )
        theory = mmc_metrics(lam, service_rate, doctors)
        results = run_replications(config, reps)
        wq, wq_ci = mean_ci([r.avg_wait for r in results])
        lq, _ = mean_ci([r.avg_queue_length for r in results])
        p_wait, _ = mean_ci([r.p_wait for r in results])
        w_system, _ = mean_ci([r.avg_time_in_system for r in results])
        error = 100 * (wq - theory.wq_minutes) / theory.wq_minutes if theory.wq_minutes else 0.0
        print(
            f"{label:<22}{theory.utilisation:>6.3f}{wq:>9.2f}{wq_ci:>7.2f}{theory.wq_minutes:>9.2f}{error:>7.1f}"
            f"{lq:>9.3f}{theory.lq:>9.3f}{p_wait:>8.3f}{theory.p_wait:>8.3f}"
            f"{w_system:>8.2f}{theory.w_minutes:>8.2f}"
        )
    print("-" * len(header))
    print("Simulated values come from one run per replication; theory is exact (Erlang C).")


# --------------------------------------------------------------------------- #
# recommendation
# --------------------------------------------------------------------------- #
def print_recommendation(rows):
    ranked = []
    for label, results in rows:
        compliance = mean(r.by_severity[CRITICAL].compliance_pct for r in results)
        avg_wait = mean(r.avg_wait for r in results)
        util = mean(r.utilisation for r in results)
        ranked.append((compliance, -avg_wait, label, util))

    ranked.sort(reverse=True)
    best_compliance, neg_wait, best_label, best_util = ranked[0]
    print("\n" + "=" * 70)
    print("RECOMMENDATION")
    print("=" * 70)
    print(f"Best critical-care performance: {best_label}")
    print(f"  Critical patients seen within 15 min : {best_compliance:.1f}%")
    print(f"  Average waiting time (all patients)  : {-neg_wait:.1f} min")
    print(f"  Doctor utilisation                   : {best_util * 100:.1f}%")
    print("Priority triage is what protects critical patients: FIFO usually has a")
    print("lower average wait for mild patients but a far worse worst case for")
    print("critical ones. Adding a doctor or a fast-track lane improves the flow")
    print("of mild patients; compare the cost of each option against the gain.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reps", type=int, default=5, help="replications per scenario (default 5)")
    parser.add_argument("--hours", type=float, default=8.0, help="simulation length in hours (default 8)")
    parser.add_argument("--lambda-rate", dest="arrival_rate", type=float, default=18.0,
                        help="arrival rate in patients/hour (default 18)")
    parser.add_argument("--doctors", type=int, default=3, help="number of doctors (default 3)")
    parser.add_argument("--skip-validation", action="store_true", help="skip the M/M/c section")
    args = parser.parse_args()

    base = SimulationConfig(
        arrival_rate=args.arrival_rate,
        num_doctors=args.doctors,
        duration_hours=args.hours,
    )
    print("Default configuration")
    print(f"  duration {base.duration_hours:.1f} h | lambda {base.arrival_rate:.1f}/h | "
          f"{base.num_doctors} doctors")
    print(f"  E[S] = {base.mean_service_time:.2f} min | rho = {base.traffic_intensity:.2f} "
          f"({'stable' if base.is_stable else 'UNSTABLE'})")
    print(f"  severity mix: " + ", ".join(
        f"{SEVERITY_LABELS[s]} {100 * base.probabilities[s]:.0f}%" for s in SEVERITIES))

    rows = print_scenario_table(base, args.reps)
    if not args.skip_validation:
        print_validation(args.reps)
    print_recommendation(rows)


if __name__ == "__main__":
    main()
