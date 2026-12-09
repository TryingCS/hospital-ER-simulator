"""Build the report charts and the PDF.

Run:  .venv/bin/python build_report.py
Input: REPORT.md  ->  Output: REPORT.pdf (+ report_assets/*.png)
"""

from __future__ import annotations

import pathlib
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
ASSETS = ROOT / "report_assets"
ASSETS.mkdir(exist_ok=True)

RED, ORANGE, GREEN, BLUE, INK, MUTED = "#e5484d", "#f76b15", "#30a46c", "#2563eb", "#182231", "#5d6d82"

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


def scenario_chart():
    scenarios = ["A. FIFO", "B. Priority", "C. Fast-track", "D. Priority +1 doctor"]
    critical = [2.7, 1.2, 2.4, 0.4]
    urgent = [2.8, 1.6, 4.3, 0.5]
    mild = [2.5, 3.8, 26.5, 0.7]

    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    x = range(len(scenarios))
    width = 0.26
    for offset, values, label, color in (
        (-width, critical, "Critical", RED),
        (0.0, urgent, "Urgent", ORANGE),
        (width, mild, "Mild", GREEN),
    ):
        bars = ax.bar([i + offset for i in x], values, width, label=label, color=color)
        ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8, color=MUTED)

    ax.set_xticks(list(x))
    ax.set_xticklabels(scenarios, fontsize=9)
    ax.set_ylabel("Average waiting time (minutes)")
    ax.set_title("Average wait per severity in the four scenarios\n(10 replications, 8 h, λ = 18/h, 3 doctors)",
                 fontsize=10.5, loc="left")
    ax.set_ylim(0, 29)
    ax.grid(axis="y", zorder=0)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="upper left")
    return _save(fig, "fig1_scenarios.png")


def doctors_chart():
    doctors = list(range(1, 9))
    series = {
        "λ = 18/h (ρ = 0.66 with c = 3)": ([14.55, 3.94, 1.33, 0.42, 0.09, 0.03, 0.0, 0.0], BLUE),
        "λ = 24/h (ρ = 0.88 with c = 3)": ([17.73, 5.08, 2.05, 0.73, 0.30, 0.06, 0.01, 0.0], ORANGE),
        "λ = 30/h (ρ = 1.10 with c = 3)": ([23.57, 6.09, 2.77, 1.34, 0.54, 0.26, 0.08, 0.03], RED),
    }
    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    for label, (values, color) in series.items():
        ax.plot(doctors, values, marker="o", markersize=4.5, linewidth=2, color=color, label=label)

    ax.axhline(15, color=MUTED, linestyle="--", linewidth=1)
    ax.text(8.05, 15, "15 min target", va="center", fontsize=8, color=MUTED)
    ax.set_xticks(doctors)
    ax.set_xlabel("Number of doctors (c)")
    ax.set_ylabel("Critical average wait (minutes)")
    ax.set_title("Critical wait against the number of doctors\n(priority triage, 10 replications of 24 h, seeds 42–51)",
                 fontsize=10.5, loc="left")
    ax.set_xlim(0.8, 8.2)
    ax.set_ylim(0, 26)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper right", fontsize=8.5)
    return _save(fig, "fig2_doctors.png")


def validation_chart():
    labels = ["c=3, λ=18\nρ=0.66", "c=3, λ=22\nρ=0.81", "c=2, λ=12\nρ=0.66"]
    sim = [3.23, 9.05, 6.15]
    err = [0.57, 2.24, 0.97]
    theory = [2.82, 7.49, 5.09]

    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    x = range(len(labels))
    width = 0.34
    bars_sim = ax.bar([i - width / 2 for i in x], sim, width, yerr=err, capsize=4,
                      label="Simulation (mean ± 95 %)", color=BLUE)
    bars_theory = ax.bar([i + width / 2 for i in x], theory, width,
                         label="M/M/c theory (Erlang C)", color="#9db4d8")
    ax.bar_label(bars_sim, fmt="%.2f", padding=8, fontsize=8, color=INK)
    ax.bar_label(bars_theory, fmt="%.2f", padding=3, fontsize=8, color=MUTED)

    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylabel("Average waiting time Wq (minutes)")
    ax.set_title("Validation: simulated average wait against M/M/c theory\n(10 replications of 72 h, FIFO, identical service)",
                 fontsize=10.5, loc="left")
    ax.set_ylim(0, 13)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper left")
    for bar in bars_sim:
        bar.set_zorder(3)
    return _save(fig, "fig3_validation.png")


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
    return body


def build_pdf():
    from weasyprint import HTML

    body = markdown_to_html((ROOT / "REPORT.md").read_text(encoding="utf-8"))
    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )
    (ASSETS / "report.html").write_text(html, encoding="utf-8")
    out = ROOT / "REPORT.pdf"
    HTML(string=html, base_url=str(ROOT)).write_pdf(out)
    return out


if __name__ == "__main__":
    for maker in (scenario_chart, doctors_chart, validation_chart):
        print("chart:", maker())
    print("pdf:", build_pdf())
