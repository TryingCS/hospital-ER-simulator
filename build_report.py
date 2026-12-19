"""Build the whole report from one command.

Run:  .venv/bin/python build_report.py

The command does four steps:
  1. runs the experiments and writes the tables to results/*.csv
  2. draws the three charts from those CSV files
  3. writes the generated tables into REPORT.md (between the
     <!-- BEGIN name --> and <!-- END name --> markers)
  4. makes REPORT.pdf from REPORT.md

Use --from-csv to skip step 1 and rebuild the charts, tables and PDF from the
CSV files that are already in results/.
"""

from __future__ import annotations

import argparse
import csv
import pathlib
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import experiments as exp  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
ASSETS = ROOT / "report_assets"
RESULTS = ROOT / "results"
ASSETS.mkdir(exist_ok=True)

RED, ORANGE, GREEN, BLUE, INK, MUTED = "#e5484d", "#f76b15", "#30a46c", "#2563eb", "#182231", "#5d6d82"
TABLE_NAMES = ("scenarios", "doctors_sweep", "validation", "abandonment")

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.edgecolor": "#d5deea",
    "axes.labelcolor": INK,
    "text.color": INK,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "grid.color": "#e7edf5",
    "figure.dpi": 200,
})


def _save(fig, name):
    path = ASSETS / name
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- #
# CSV input
# --------------------------------------------------------------------------- #
def _number(text: str):
    if text == "":
        return ""
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def load_csv(name: str) -> list[dict]:
    with (RESULTS / f"{name}.csv").open(newline="", encoding="utf-8") as handle:
        return [{key: _number(value) for key, value in row.items()}
                for row in csv.DictReader(handle)]


# --------------------------------------------------------------------------- #
# charts (data comes from the CSV files)
# --------------------------------------------------------------------------- #
def scenario_chart(rows: list[dict]):
    labels = [r["short"] for r in rows]
    critical = [r["critical"] for r in rows]
    urgent = [r["urgent"] for r in rows]
    mild = [r["mild"] for r in rows]

    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    x = range(len(rows))
    width = 0.26
    for offset, values, label, color in (
        (-width, critical, "Critical", RED),
        (0.0, urgent, "Urgent", ORANGE),
        (width, mild, "Mild", GREEN),
    ):
        bars = ax.bar([i + offset for i in x], values, width, label=label, color=color)
        ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8, color=MUTED)

    first = rows[0]
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylabel("Average waiting time (minutes)")
    ax.set_title(
        "Average wait per severity in the four scenarios\n"
        f"({first['reps']} replications, {first['hours']:g} h, "
        f"λ = {first['lambda']:g}/h, {first['doctors']} doctors)",
        fontsize=10.5, loc="left",
    )
    ax.set_ylim(0, max(max(critical), max(urgent), max(mild)) * 1.1)
    ax.grid(axis="y", zorder=0)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="upper left")
    return _save(fig, "fig1_scenarios.png")


def doctors_chart(sweep: list[dict]):
    rates = sorted({r["lambda"] for r in sweep})
    colors = {"18.0": BLUE, "24.0": ORANGE, "30.0": RED}
    fallback = (BLUE, ORANGE, RED, GREEN)

    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    all_doctors = sorted({r["doctors"] for r in sweep})
    highest = 0.0
    for index, rate in enumerate(rates):
        rows = sorted((r for r in sweep if r["lambda"] == rate), key=lambda r: r["doctors"])
        doctors = [r["doctors"] for r in rows]
        waits = [r["critical_wait"] for r in rows]
        highest = max(highest, max(waits))
        rho3 = next((r["rho"] for r in rows if r["doctors"] == 3), rows[0]["rho"])
        color = colors.get(str(rate), fallback[index % len(fallback)])
        ax.plot(doctors, waits, marker="o", markersize=4.5, linewidth=2, color=color,
                label=f"λ = {rate:g}/h (ρ = {rho3:.2f} with c = 3)")

    first = sweep[0]
    seed = int(first.get("seed", 42)) if "seed" in first else 42
    last_seed = seed + int(first["reps"]) - 1
    ax.axhline(15, color=MUTED, linestyle="--", linewidth=1)
    ax.text(all_doctors[-1] + 0.05, 15, "15 min target", va="center", fontsize=8, color=MUTED)
    ax.set_xticks(all_doctors)
    ax.set_xlabel("Number of doctors (c)")
    ax.set_ylabel("Critical average wait (minutes)")
    ax.set_title(
        "Critical wait against the number of doctors\n"
        f"(priority triage, {first['reps']} replications of {first['hours']:g} h, "
        f"seeds {seed}–{last_seed})",
        fontsize=10.5, loc="left",
    )
    ax.set_xlim(all_doctors[0] - 0.2, all_doctors[-1] + 0.2)
    ax.set_ylim(0, highest * 1.1)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper right", fontsize=8.5)
    return _save(fig, "fig2_doctors.png")


def validation_chart(rows: list[dict]):
    labels = [f"{r['case']}\nρ={r['rho']:.2f}" for r in rows]
    sim = [r["wq_sim"] for r in rows]
    err = [r["wq_ci"] for r in rows]
    theory = [r["wq_theory"] for r in rows]

    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    x = range(len(rows))
    width = 0.34
    bars_sim = ax.bar([i - width / 2 for i in x], sim, width, yerr=err, capsize=4,
                      label="Simulation (mean ± 95 %)", color=BLUE)
    bars_theory = ax.bar([i + width / 2 for i in x], theory, width,
                         label="M/M/c theory (Erlang C)", color="#9db4d8")
    ax.bar_label(bars_sim, fmt="%.2f", padding=8, fontsize=8, color=INK)
    ax.bar_label(bars_theory, fmt="%.2f", padding=3, fontsize=8, color=MUTED)

    first = rows[0]
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylabel("Average waiting time Wq (minutes)")
    ax.set_title(
        "Validation: simulated average wait against M/M/c theory\n"
        f"({first['reps']} replications of {first['hours']:g} h, FIFO, identical service)",
        fontsize=10.5, loc="left",
    )
    ax.set_ylim(0, max(s + e for s, e in zip(sim, err)) * 1.12)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper left")
    for bar in bars_sim:
        bar.set_zorder(3)
    return _save(fig, "fig3_validation.png")


# --------------------------------------------------------------------------- #
# Markdown tables (the numbers come from the CSV files)
# --------------------------------------------------------------------------- #
def md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def _bold(cell: str) -> str:
    return f"**{cell}**"


def _pct(value: float) -> str:
    return "0 %" if abs(value) < 0.05 else f"{value:.1f} %"


def scenario_table(rows: list[dict]) -> str:
    best_wq = min(r["wq"] for r in rows)
    best_critical = min(r["critical"] for r in rows)
    best_three = min(r["critical"] for r in rows[:3])   # best of A, B, C
    body = []
    for r in rows:
        wq = f"{r['wq']:.1f}"
        critical = f"{r['critical']:.1f}"
        compliance = f"{r['c_le_15_pct']:.1f}"
        if abs(r["wq"] - best_wq) < 1e-9:
            wq = _bold(wq)
        if abs(r["critical"] - best_critical) < 1e-9 or abs(r["critical"] - best_three) < 1e-9:
            critical = _bold(critical)
        if r["c_le_15_pct"] >= 95.0:
            compliance = _bold(compliance)
        body.append([
            r["scenario"], f"{r['arrived']:.0f}", f"{r['treated']:.0f}", wq, critical,
            f"{r['urgent']:.1f}", f"{r['mild']:.1f}", f"{r['util_pct']:.1f}", compliance,
            f"{r['max_queue']:.0f}",
        ])
    return md_table(
        ["Scenario", "Arrived", "Treated", "Wq", "Critical", "Urgent", "Mild",
         "Util %", "C≤15 %", "Max queue"],
        body,
    )


def doctors_table(sweep: list[dict]) -> str:
    rate = sweep[0]["lambda"]
    rows = sorted((r for r in sweep if r["lambda"] == rate), key=lambda r: r["doctors"])
    body = [
        [f"{r['doctors']:.0f}", f"{r['rho']:.2f}", f"{r['critical_wait']:.2f}",
         f"{r['c_le_15_pct']:.1f}", f"{r['util_pct']:.1f}"]
        for r in rows
    ]
    return md_table(["c", f"ρ at λ = {rate:g}", "Critical wait (min)", "C≤15 %", "Util %"], body)


def doctors_summary_table(sweep: list[dict]) -> str:
    rates = sorted({r["lambda"] for r in sweep})
    body = []
    for rate in rates:
        rows = sorted((r for r in sweep if r["lambda"] == rate), key=lambda r: r["doctors"])
        rho3 = next((r["rho"] for r in rows if r["doctors"] == 3), rows[0]["rho"])
        ok = next((r for r in rows if r["c_le_15_pct"] >= 95.0), None)
        body.append([
            f"{rate:g}",
            f"{rho3:.2f}",
            f"{ok['doctors']:.0f}" if ok else "–",
            f"{ok['critical_wait']:.2f} min ({ok['c_le_15_pct']:.1f} %)" if ok else "–",
        ])
    return md_table(
        ["λ (patients/h)", "ρ with c = 3", "Smallest c for 95 %", "Critical wait at that c"],
        body,
    )


def validation_table(rows: list[dict]) -> str:
    body = [
        [r["case"], f"{r['rho']:.3f}", f"{r['wq_sim']:.2f}", f"{r['wq_ci']:.2f}",
         f"{r['wq_theory']:.2f}", f"{r['error_pct']:+.1f} %", f"{r['lq_sim']:.3f}",
         f"{r['lq_theory']:.3f}", f"{r['p_wait_sim']:.3f}", f"{r['p_wait_theory']:.3f}"]
        for r in rows
    ]
    return md_table(
        ["Case", "ρ", "Wq sim", "±95 %", "Wq theory", "Error", "Lq sim", "Lq theory",
         "P(wait) sim", "P(wait) theory"],
        body,
    )


def abandonment_table(rows: list[dict]) -> str:
    body = [
        [r["rule"], f"{r['mild_wait']:.1f} min", _pct(r["abandonment_pct"]),
         f"{r['max_queue']:.0f}", f"{r['treated']:.0f}"]
        for r in rows
    ]
    return md_table(["Rule", "Mild wait", "Abandonment", "Max queue", "Treated"], body)


TABLE_MARKERS = re.compile(
    r"(<!-- BEGIN (?P<name>[a-z-]+) -->\n)(?P<body>.*?)(<!-- END (?P=name) -->)",
    re.DOTALL,
)


def update_tables(source: str, tables: dict[str, str]) -> str:
    """Replace the text between each BEGIN/END marker pair with a new table."""
    def replace_marker(match: re.Match) -> str:
        name = match.group("name")
        if name not in tables:
            return match.group(0)
        return match.group(1) + tables[name] + "\n" + match.group(4)

    return TABLE_MARKERS.sub(replace_marker, source)


# --------------------------------------------------------------------------- #
# Markdown -> HTML -> PDF
# --------------------------------------------------------------------------- #
CSS = """
@page {
  size: A4;
  margin: 15mm 16mm 17mm 16mm;
  @bottom-center { content: counter(page) " / " counter(pages);
                   font-family: "DejaVu Sans"; font-size: 8pt; color: #8794a6; }
}
body { font-family: "DejaVu Sans", sans-serif; font-size: 9.5pt; line-height: 1.42;
       color: #1f2937; }
h1 { font-size: 20pt; line-height: 1.2; margin: 0 0 4pt 0; color: #101828; }
h2 { font-size: 13pt; margin: 14pt 0 6pt 0; color: #101828;
     border-bottom: 1px solid #dce4ef; padding-bottom: 3pt; break-after: avoid; }
h3 { font-size: 10.6pt; margin: 12pt 0 4pt 0; color: #1d4ed8; break-after: avoid; }
p { margin: 0 0 6pt 0; text-align: justify; }
ul, ol { margin: 0 0 6pt 0; padding-left: 15pt; }
li { margin-bottom: 2.5pt; text-align: justify; }
hr { border: none; border-top: 1px solid #e6ecf4; margin: 12pt 0; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 9pt 0;
        font-size: 7.9pt; }
tr { break-inside: avoid; }
thead { display: table-header-group; }
th { background: #eef3f9; text-align: left; padding: 3.5pt 4pt; font-weight: 600;
     border-bottom: 1px solid #c9d6e6; color: #101828; }
td { padding: 3pt 4pt; border-bottom: 1px solid #eef2f7; vertical-align: top; }
tr:nth-child(even) td { background: #fafcfe; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.2pt;
       background: #f2f6fb; padding: 0 2pt; border-radius: 2pt; }
pre { background: #f6f9fd; border: 1px solid #e3ebf5; border-radius: 3pt;
      padding: 6pt 8pt; font-size: 7.9pt; line-height: 1.35; overflow: hidden;
      break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 7.9pt; }
img { max-width: 100%; display: block; margin: 8pt auto 2pt auto; }
blockquote { margin: 6pt 0; padding: 5pt 9pt; background: #f2f6fb;
             border-left: 3px solid #2563eb; color: #374151; }
a { color: #1d4ed8; text-decoration: none; }
.toc { font-size: 9pt; }
"""


def markdown_to_html(source: str) -> str:
    import markdown

    # Drop the artifact-only table-of-contents marker; the PDF gets its own list.
    source = source.replace('[//]: # "toc"\n', "")
    body = markdown.markdown(
        source,
        extensions=["tables", "fenced_code", "sane_lists", "attr_list"],
    )
    # A list that starts at 10 (e.g. the limitations 10-15) keeps its numbers:
    # WeasyPrint ignores the HTML start attribute, so set the counter in CSS too.
    body = re.sub(
        r'<ol start="(\d+)">',
        lambda m: f'<ol start="{m.group(1)}" style="counter-reset: list-item {int(m.group(1)) - 1}">',
        body,
    )
    return body


def build_pdf(source: str) -> pathlib.Path:
    from weasyprint import HTML

    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>{markdown_to_html(source)}</body></html>"
    )
    (ASSETS / "report.html").write_text(html, encoding="utf-8")
    out = ROOT / "REPORT.pdf"
    HTML(string=html, base_url=str(ROOT)).write_pdf(out)
    return out


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main():
    parser = argparse.ArgumentParser(
        description="Run the experiments and build the report (REPORT.md tables, charts, REPORT.pdf).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--from-csv", action="store_true",
                        help="do not run the simulation; use the CSV files already in results/")
    parser.add_argument("--reps", type=int, default=exp.REPORT_REPS,
                        help=f"replications per table (default {exp.REPORT_REPS})")
    args = parser.parse_args()

    if args.from_csv:
        missing = [name for name in TABLE_NAMES if not (RESULTS / f"{name}.csv").exists()]
        if missing:
            parser.error("missing results/*.csv for: " + ", ".join(missing)
                         + " - run the command without --from-csv first")
    else:
        print("Running the experiments and writing results/*.csv (this takes a minute or two)...")
        for name, path in exp.export_all(RESULTS, reps=args.reps).items():
            print(f"  csv: {path}")

    scenarios = load_csv("scenarios")
    sweep = load_csv("doctors_sweep")
    validation = load_csv("validation")
    abandonment = load_csv("abandonment")

    print("chart:", scenario_chart(scenarios))
    print("chart:", doctors_chart(sweep))
    print("chart:", validation_chart(validation))

    tables = {
        "scenarios": scenario_table(scenarios),
        "doctors": doctors_table(sweep),
        "doctors-summary": doctors_summary_table(sweep),
        "validation": validation_table(validation),
        "abandonment": abandonment_table(abandonment),
    }
    report_path = ROOT / "REPORT.md"
    source = report_path.read_text(encoding="utf-8")
    updated = update_tables(source, tables)
    if updated != source:
        report_path.write_text(updated, encoding="utf-8")
    print("report:", report_path)
    print("pdf:", build_pdf(updated))


if __name__ == "__main__":
    main()
