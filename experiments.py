"""Scenario comparison, M/M/c validation and sensitivity sweeps.

The tables are printed in the console and can be written to CSV files
(``--csv DIR``, or ``export_all()`` used by ``build_report.py``).
"""

from __future__ import annotations

import argparse
import csv
import pathlib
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

ROOT = pathlib.Path(__file__).resolve().parent
DEFAULT_CSV_DIR = ROOT / "results"

# Settings of the tables used in the report.  build_report.py calls export_all().
REPORT_REPS = 10
SCENARIO_HOURS = 8.0
VALIDATION_HOURS = 72.0
VALIDATION_CASES = (
    ("c=3, λ=18", 18.0, 3),
    ("c=3, λ=22", 22.0, 3),
    ("c=2, λ=12", 12.0, 2),
)
SWEEP_HOURS = 24.0
SWEEP_RATES = (18.0, 24.0, 30.0)
SWEEP_DOCTORS = range(1, 9)
ABANDON_RATE = 30.0
ABANDON_HOURS = 24.0
ABANDON_LIMITS = (None, 30.0, 60.0)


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
def scenario_definitions(base: SimulationConfig) -> list[tuple[str, str, SimulationConfig]]:
    """Return (full label, short label, config) for each of the four options."""
    return [
        ("A. FIFO, no priority", "A. FIFO", replace(base, scenario=SCENARIO_FIFO)),
        ("B. Priority triage", "B. Priority", replace(base, scenario=SCENARIO_PRIORITY)),
        ("C. Fast-track lane", "C. Fast-track", replace(base, scenario=SCENARIO_FAST_TRACK)),
        ("D. Priority + 1 doctor", "D. Priority +1 doctor",
         replace(base, scenario=SCENARIO_PRIORITY, num_doctors=base.num_doctors + 1)),
    ]


def scenario_rows(base: SimulationConfig, reps: int) -> list[dict]:
    """One row per scenario: averages over ``reps`` replications."""
    rows = []
    for label, short, config in scenario_definitions(base):
        results = run_replications(config, reps)
        rows.append({
            "scenario": label,
            "short": short,
            "arrived": mean(r.total_arrived for r in results),
            "treated": mean(r.total_treated for r in results),
            "wq": mean(r.avg_wait for r in results),
            "critical": mean(r.by_severity[CRITICAL].avg_wait for r in results),
            "urgent": mean(r.by_severity[URGENT].avg_wait for r in results),
            "mild": mean(r.by_severity[MILD].avg_wait for r in results),
            "util_pct": 100 * mean(r.utilisation for r in results),
            "c_le_15_pct": mean(r.by_severity[CRITICAL].compliance_pct for r in results),
            "u_le_45_pct": mean(r.by_severity[URGENT].compliance_pct for r in results),
            "m_le_90_pct": mean(r.by_severity[MILD].compliance_pct for r in results),
            "max_queue": mean(r.max_queue_length for r in results),
            "lambda": config.arrival_rate,
            "doctors": config.num_doctors,
            "hours": config.duration_hours,
            "reps": reps,
        })
    return rows


def print_scenario_table(base: SimulationConfig, reps: int) -> list[dict]:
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

    rows = scenario_rows(base, reps)
    for r in rows:
        print(
            f"{r['scenario']:<24}{r['arrived']:>8.0f}{r['treated']:>8.0f}{r['wq']:>8.1f}"
            f"{r['critical']:>8.1f}{r['urgent']:>8.1f}{r['mild']:>8.1f}{r['util_pct']:>8.1f}"
            f"{r['c_le_15_pct']:>8.1f}{r['u_le_45_pct']:>8.1f}{r['m_le_90_pct']:>8.1f}"
            f"{r['max_queue']:>7.0f}"
        )
    print("-" * len(header))
    print("Wq: average waiting time (min).  C<=15 / U<=45 / M<=90: % seen within target.")
    return rows


# --------------------------------------------------------------------------- #
# M/M/c validation
# --------------------------------------------------------------------------- #
def validation_rows(reps: int, duration_hours: float = VALIDATION_HOURS) -> list[dict]:
    """Simulated values against exact M/M/c results for three loads."""
    mean_service = SimulationConfig().mean_service_time
    service_rate = 60.0 / mean_service
    rows = []
    for case, lam, doctors in VALIDATION_CASES:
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
        rows.append({
            "case": case,
            "lambda": lam,
            "doctors": doctors,
            "rho": theory.utilisation,
            "wq_sim": wq,
            "wq_ci": wq_ci,
            "wq_theory": theory.wq_minutes,
            "error_pct": error,
            "lq_sim": lq,
            "lq_theory": theory.lq,
            "p_wait_sim": p_wait,
            "p_wait_theory": theory.p_wait,
            "w_sim": w_system,
            "w_theory": theory.w_minutes,
            "hours": duration_hours,
            "reps": reps,
        })
    return rows


def print_validation(reps: int, duration_hours: float = VALIDATION_HOURS) -> list[dict]:
    mean_service = SimulationConfig().mean_service_time
    service_rate = 60.0 / mean_service

    header = (
        f"{'Case':<12}{'rho':>6}{'Wq sim':>9}{'+-95%':>7}{'Wq theo':>9}{'err%':>7}"
        f"{'Lq sim':>9}{'Lq theo':>9}{'Pw sim':>8}{'Pw theo':>8}{'W sim':>8}{'W theo':>8}"
    )
    print("\n" + "=" * len(header))
    print("VALIDATION AGAINST M/M/c THEORY   (FIFO, identical exponential service)")
    print(f"mean service time = {mean_service:.2f} min -> mu = {service_rate:.3f} patients/h, "
          f"{reps} replications of {duration_hours:.0f} h")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    rows = validation_rows(reps, duration_hours)
    for r in rows:
        print(
            f"{r['case']:<12}{r['rho']:>6.3f}{r['wq_sim']:>9.2f}{r['wq_ci']:>7.2f}"
            f"{r['wq_theory']:>9.2f}{r['error_pct']:>7.1f}{r['lq_sim']:>9.3f}"
            f"{r['lq_theory']:>9.3f}{r['p_wait_sim']:>8.3f}{r['p_wait_theory']:>8.3f}"
            f"{r['w_sim']:>8.2f}{r['w_theory']:>8.2f}"
        )
    print("-" * len(header))
    print("Simulated values come from one run per replication; theory is exact (Erlang C).")
    return rows


# --------------------------------------------------------------------------- #
# sensitivity sweeps
# --------------------------------------------------------------------------- #
def doctors_sweep_rows(
    reps: int = REPORT_REPS,
    duration_hours: float = SWEEP_HOURS,
    rates=SWEEP_RATES,
    doctors=SWEEP_DOCTORS,
) -> list[dict]:
    """Priority triage: critical wait and compliance for each load and c."""
    rows = []
    for lam in rates:
        base = SimulationConfig(
            arrival_rate=lam,
            duration_hours=duration_hours,
            scenario=SCENARIO_PRIORITY,
        )
        for count in doctors:
            config = replace(base, num_doctors=count)
            results = run_replications(config, reps)
            rows.append({
                "lambda": lam,
                "doctors": count,
                "rho": config.traffic_intensity,
                "critical_wait": mean(r.by_severity[CRITICAL].avg_wait for r in results),
                "c_le_15_pct": mean(r.by_severity[CRITICAL].compliance_pct for r in results),
                "util_pct": 100 * mean(r.utilisation for r in results),
                "hours": duration_hours,
                "reps": reps,
            })
    return rows


def abandonment_rows(
    reps: int = REPORT_REPS,
    duration_hours: float = ABANDON_HOURS,
    arrival_rate: float = ABANDON_RATE,
    num_doctors: int = 3,
    limits=ABANDON_LIMITS,
) -> list[dict]:
    """Overloaded ER: effect of the optional mild-patient leaving rule."""
    base = SimulationConfig(
        arrival_rate=arrival_rate,
        num_doctors=num_doctors,
        duration_hours=duration_hours,
        scenario=SCENARIO_PRIORITY,
    )
    rows = []
    for limit in limits:
        config = replace(base, abandon_after=limit)
        results = run_replications(config, reps)
        rows.append({
            "rule": "Never leave" if limit is None else f"Leave after {limit:.0f} min",
            "abandon_after_min": "" if limit is None else limit,
            "mild_wait": mean(r.by_severity[MILD].avg_wait for r in results),
            "abandonment_pct": 100 * mean(r.abandonment_rate for r in results),
            "max_queue": mean(r.max_queue_length for r in results),
            "treated": mean(r.total_treated for r in results),
            "lambda": arrival_rate,
            "doctors": num_doctors,
            "hours": duration_hours,
            "reps": reps,
        })
    return rows


# --------------------------------------------------------------------------- #
# CSV export
# --------------------------------------------------------------------------- #
def write_csv(path, rows: list[dict]) -> pathlib.Path:
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return path
    fields = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: round(value, 6) if isinstance(value, float) else value
                for key, value in row.items()
            })
    return path


def export_all(outdir=DEFAULT_CSV_DIR, reps: int = REPORT_REPS) -> dict[str, pathlib.Path]:
    """Run the four report experiments and write one CSV per table."""
    outdir = pathlib.Path(outdir)
    base = SimulationConfig(duration_hours=SCENARIO_HOURS)
    tables = {
        "scenarios": scenario_rows(base, reps),
        "doctors_sweep": doctors_sweep_rows(reps),
        "validation": validation_rows(reps),
        "abandonment": abandonment_rows(reps),
    }
    return {name: write_csv(outdir / f"{name}.csv", rows) for name, rows in tables.items()}


# --------------------------------------------------------------------------- #
# recommendation
# --------------------------------------------------------------------------- #
def print_recommendation(rows: list[dict]):
    ranked = []
    for r in rows:
        ranked.append((r["c_le_15_pct"], -r["wq"], r["scenario"], r["util_pct"]))

    ranked.sort(reverse=True)
    best_compliance, neg_wait, best_label, best_util = ranked[0]
    print("\n" + "=" * 70)
    print("RECOMMENDATION")
    print("=" * 70)
    print(f"Best critical-care performance: {best_label}")
    print(f"  Critical patients seen within 15 min : {best_compliance:.1f}%")
    print(f"  Average waiting time (all patients)  : {-neg_wait:.1f} min")
    print(f"  Doctor utilisation                   : {best_util:.1f}%")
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
    parser.add_argument("--csv", metavar="DIR",
                        help="also export the four report tables to CSV files in DIR")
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

    if args.csv:
        print("\nCSV export (10 replications, report settings)")
        for name, path in export_all(args.csv).items():
            print(f"  {name:<15} {path}")


if __name__ == "__main__":
    main()
