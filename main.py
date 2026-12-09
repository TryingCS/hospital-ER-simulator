"""Entry point: GUI by default, console simulation with --cli."""

from __future__ import annotations

import argparse
import sys

from config import (
    SCENARIO_FAST_TRACK,
    SCENARIO_FIFO,
    SCENARIO_PRIORITY,
    SimulationConfig,
)
from simulation import EmergencyRoom
from statistics import build_result


def run_console(config: SimulationConfig):
    result = build_result(EmergencyRoom(config).run())
    print("\n".join(result.summary_lines()))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Hospital Emergency Room Triage Simulator")
    parser.add_argument("--cli", action="store_true", help="run one simulation in the terminal, no GUI")
    parser.add_argument("--scenario", default=SCENARIO_PRIORITY,
                        choices=[SCENARIO_FIFO, SCENARIO_PRIORITY, SCENARIO_FAST_TRACK])
    parser.add_argument("--lambda-rate", dest="arrival_rate", type=float, default=18.0,
                        help="arrival rate in patients/hour")
    parser.add_argument("--doctors", type=int, default=3)
    parser.add_argument("--hours", type=float, default=8.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--abandon-after", type=float, default=None,
                        help="mild patients leave after N minutes of waiting")
    args = parser.parse_args()

    config = SimulationConfig(
        arrival_rate=args.arrival_rate,
        num_doctors=args.doctors,
        duration_hours=args.hours,
        seed=args.seed,
        scenario=args.scenario,
        abandon_after=args.abandon_after,
    )

    if args.cli:
        run_console(config)
        return 0

    try:
        import gui
    except ImportError as error:
        print(f"GUI unavailable ({error}).\n"
              "Install the dependencies with:  pip install -r requirements.txt\n"
              "Falling back to the console simulation.\n", file=sys.stderr)
        run_console(config)
        return 1

    gui.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
