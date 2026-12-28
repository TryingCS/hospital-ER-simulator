"""CustomTkinter dashboard for the hospital emergency room simulator.

The simulation does not start by itself. The user sets the parameters, then presses
Start. The run is computed at once and played back from its recorded timeline, so
the ward view, the metrics and the charts stay in sync and can be paused,
restarted or sped up at any time. A change of settings after a run marks the run as
old; the new settings apply at the next Start.

The "Compare runs" card keeps earlier results, compares the scenario options at
the current load and answers the main questions in plain words.
"""

from __future__ import annotations

import bisect
import time as _time
import tkinter as tk
from dataclasses import replace
from tkinter import filedialog, messagebox

import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

import customtkinter as ctk  # noqa: E402

from config import (  # noqa: E402
    SCENARIO_FAST_TRACK,
    SCENARIO_FIFO,
    SCENARIO_PRIORITY,
    SimulationConfig,
)
from patient import (  # noqa: E402
    CRITICAL,
    MILD,
    SEVERITIES,
    SEVERITY_COLORS,
    SEVERITY_LABELS,
    URGENT,
)
from experiments import write_csv  # noqa: E402
from simulation import EmergencyRoom  # noqa: E402
from statistics import build_result  # noqa: E402

BG = "#f3f6fb"
CARD = "#ffffff"
CARD_ALT = "#eef3f9"
BORDER = "#dce4ef"
TEXT = "#182231"
MUTED = "#5d6d82"
ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
TRACK = "#dbe4f0"
GRID = "#e7edf5"
WARN = "#b45309"
GOOD = "#15803d"

TICK_MS = 90
GRID_DOTS = 14
DOT_SPACING = 15

SCENARIO_BY_LABEL = {
    "FIFO": SCENARIO_FIFO,
    "Priority": SCENARIO_PRIORITY,
    "Fast-track": SCENARIO_FAST_TRACK,
}

SHORT_SCENARIO = {
    SCENARIO_FIFO: "FIFO",
    SCENARIO_PRIORITY: "Priority",
    SCENARIO_FAST_TRACK: "Fast-track",
}


def comparison_csv_rows(rows: list[dict]) -> list[dict]:
    """Turn the saved comparison rows into CSV columns with clear names."""
    return [
        {
            "run": row["label"],
            "avg_wait_min": row["avg"],
            "critical_wait_min": row["crit"],
            "utilisation_pct": row["util"],
            "critical_within_15min_pct": row["comp"],
        }
        for row in rows
    ]


class ERApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("light")

        self.title("Hospital Emergency Room - Triage Simulator")
        self.geometry("1460x1000")
        self.minsize(1240, 960)
        self.configure(fg_color=BG)

        self.simulation: EmergencyRoom | None = None
        self.result = None
        self.frames: list[dict] = []
        self.frame_times: list[float] = []
        self.duration = 480.0

        self.running = False
        self.wall_start = 0.0
        self.sim_offset = 0.0
        self.speed = 12.0
        self.current_time = 0.0
        self.doctor_cards_shown = 0
        self._chart_counter = 0
        self._generation = 0  # invalidates tick chains left over from a restart
        self.stale = False  # True when the settings changed after the last run

        self.compare_rows: list[dict] = []
        self.answer_text = ""

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0, minsize=215)
        self.grid_rowconfigure(1, weight=1, minsize=390)
        self.grid_rowconfigure(2, weight=0, minsize=265)

        self._build_sidebar()
        self._build_ward()
        self._build_results()
        self._build_compare()
        self._sync_labels()
        self._refresh_compare()

        self.play_button.configure(text="Start")
        self.status_label.configure(text="Not started \u00b7 set the parameters, then press Start")
        self.clock_label.configure(text="Clock: 0.00 h")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ layout
    def _card(self, parent, title):
        frame = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        ctk.CTkLabel(frame, text=title.upper(), font=ctk.CTkFont(size=10, weight="bold"),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=16, pady=(10, 0))
        body = ctk.CTkFrame(frame, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(8, 12))
        return frame, body

    def _divider(self, parent, before=12, after=4):
        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(fill="x", pady=(before, after))

    def _add_slider(self, parent, title, minimum, maximum, steps, initial, suffix=""):
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(header, text=title, font=ctk.CTkFont(size=12), text_color=MUTED,
                     anchor="w").pack(side="left")
        value = ctk.CTkLabel(header, text=f"{initial}{suffix}", font=ctk.CTkFont(size=12, weight="bold"),
                             text_color=TEXT, anchor="e")
        value.pack(side="right")

        slider = ctk.CTkSlider(parent, from_=minimum, to=maximum, number_of_steps=steps,
                               height=16, fg_color=TRACK, progress_color=ACCENT,
                               button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                               command=lambda _value: self._on_control_change())
        slider.set(initial)
        slider.pack(fill="x", pady=(4, 0))
        return slider, value

    def _build_sidebar(self):
        panel = ctk.CTkScrollableFrame(self, width=320, fg_color=CARD, corner_radius=12,
                                       border_width=1, border_color=BORDER,
                                       scrollbar_button_color=CARD_ALT,
                                       scrollbar_button_hover_color=BORDER)
        panel.grid(row=0, column=0, rowspan=3, sticky="nsew", padx=(14, 8), pady=14)

        ctk.CTkLabel(panel, text="Emergency Room", font=ctk.CTkFont(size=20, weight="bold"),
                     text_color=TEXT, anchor="w").pack(fill="x", pady=(2, 0))
        ctk.CTkLabel(panel, text="Triage & waiting-time simulator",
                     font=ctk.CTkFont(size=12), text_color=MUTED,
                     anchor="w").pack(fill="x", pady=(0, 2))

        self.lambda_slider, self.lambda_value = self._add_slider(
            panel, "Arrival rate  \u03bb", 2, 60, 58, 18)
        self.doctors_slider, self.doctors_value = self._add_slider(
            panel, "Number of doctors  c", 1, 8, 7, 3)
        self.duration_slider, self.duration_value = self._add_slider(
            panel, "Simulation length", 2, 24, 22, 8)

        self._divider(panel, before=16, after=2)

        self.crit_slider, self.crit_value = self._add_slider(
            panel, "Critical share", 0, 60, 12, 10)
        self.urgent_slider, self.urgent_value = self._add_slider(
            panel, "Urgent share", 0, 80, 16, 30)
        self.mild_label = ctk.CTkLabel(panel, text="", font=ctk.CTkFont(size=11),
                                       text_color=MUTED, anchor="w")
        self.mild_label.pack(fill="x", pady=(6, 0))

        self._divider(panel, before=12, after=2)

        ctk.CTkLabel(panel, text="Priority rule", font=ctk.CTkFont(size=12),
                     text_color=MUTED, anchor="w").pack(fill="x", pady=(8, 4))
        self.scenario_seg = ctk.CTkSegmentedButton(
            panel, values=list(SCENARIO_BY_LABEL),
            command=lambda _value: self._on_control_change(),
            font=ctk.CTkFont(size=12), selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
            fg_color=CARD_ALT, unselected_color=CARD_ALT, unselected_hover_color=BORDER,
            text_color=TEXT)
        self.scenario_seg.set("Priority")
        self.scenario_seg.pack(fill="x")

        row = ctk.CTkFrame(panel, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(row, text="Random seed", font=ctk.CTkFont(size=12),
                     text_color=MUTED, anchor="w").pack(side="left")
        self.seed_entry = ctk.CTkEntry(row, width=90, height=28, fg_color=CARD_ALT,
                                       border_color=BORDER, text_color=TEXT)
        self.seed_entry.insert(0, "42")
        self.seed_entry.pack(side="right")
        self.seed_entry.bind("<KeyRelease>", lambda _event: self._on_control_change())

        self.abandon_check = ctk.CTkCheckBox(
            panel, text="Mild patients leave after 60 min",
            font=ctk.CTkFont(size=12), text_color=MUTED, checkbox_width=18, checkbox_height=18,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, border_color=BORDER,
            command=self._on_control_change)
        self.abandon_check.pack(fill="x", pady=(12, 0))

        self.load_label = ctk.CTkLabel(panel, text="", font=ctk.CTkFont(size=11),
                                       text_color=MUTED, anchor="w")
        self.load_label.pack(fill="x", pady=(12, 0))

        self._divider(panel, before=12, after=2)

        speed_row = ctk.CTkFrame(panel, fg_color="transparent")
        speed_row.pack(fill="x")
        self.speed_slider, self.speed_value = self._add_slider(
            speed_row, "Playback speed", 1, 120, 59, 12)
        # Speed changes the playback only; it must not mark the run as old.
        self.speed_slider.configure(command=lambda _value: self._sync_labels())

        buttons = ctk.CTkFrame(panel, fg_color="transparent")
        buttons.pack(fill="x", pady=(12, 4))
        self.play_button = ctk.CTkButton(buttons, text="Start", command=self.toggle_play,
                                         height=36, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                         text_color="#ffffff",
                                         font=ctk.CTkFont(size=13, weight="bold"))
        self.play_button.pack(side="left", expand=True, fill="x", padx=(0, 4))
        ctk.CTkButton(buttons, text="Restart", command=self.start, height=36,
                      fg_color=CARD_ALT, hover_color=BORDER, text_color=TEXT,
                      font=ctk.CTkFont(size=13)).pack(side="left", expand=True, fill="x", padx=(4, 0))

        self.clock_label = ctk.CTkLabel(panel, text="", font=ctk.CTkFont(size=12),
                                        text_color=TEXT, anchor="w")
        self.clock_label.pack(fill="x", pady=(6, 0))

    def _build_ward(self):
        ward = ctk.CTkFrame(self, fg_color="transparent")
        ward.grid(row=0, column=1, sticky="nsew", padx=(6, 14), pady=(14, 6))
        ward.grid_columnconfigure(0, weight=0, minsize=333)
        ward.grid_columnconfigure(1, weight=1)
        ward.grid_rowconfigure(0, weight=1)

        waiting_card, waiting_body = self._card(ward, "Waiting room")
        waiting_card.grid(row=0, column=0, sticky="nsew")

        self.room_canvas = tk.Canvas(waiting_body, width=300, height=230,
                                     bg=CARD, highlightthickness=0)
        self.room_canvas.pack(pady=(0, 6))

        counts_row = ctk.CTkFrame(waiting_body, fg_color="transparent")
        counts_row.pack(fill="x")
        self.queue_counts = {}
        for severity in SEVERITIES:
            cell = ctk.CTkFrame(counts_row, fg_color="transparent")
            cell.pack(side="left", expand=True, fill="x", padx=2)
            ctk.CTkLabel(cell, text=SEVERITY_LABELS[severity], anchor="w",
                         text_color=SEVERITY_COLORS[severity],
                         font=ctk.CTkFont(size=11, weight="bold")).pack(side="left")
            count = ctk.CTkLabel(cell, text="0", anchor="e",
                                 text_color=TEXT, font=ctk.CTkFont(size=13, weight="bold"))
            count.pack(side="right")
            self.queue_counts[severity] = count

        doctors_card, doctors_body = self._card(ward, "Doctors")
        doctors_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.doctors_grid = ctk.CTkFrame(doctors_body, fg_color="transparent")
        self.doctors_grid.pack(fill="both", expand=True)
        self.doctor_cards: list[dict] = []

    def _build_results(self):
        area = ctk.CTkFrame(self, fg_color="transparent")
        area.grid(row=1, column=1, sticky="nsew", padx=(6, 14), pady=(6, 6))
        area.grid_columnconfigure(0, weight=0, minsize=333)
        area.grid_columnconfigure(1, weight=1)
        area.grid_rowconfigure(0, weight=1)

        metrics_card, metrics_body = self._card(area, "Performance indicators")
        metrics_card.grid(row=0, column=0, sticky="nsew")

        self.metrics: dict[str, ctk.CTkLabel] = {}
        entries = [
            ("Average waiting time", "avg_wait"),
            ("Critical waiting time", "crit_wait"),
            ("Urgent waiting time", "urgent_wait"),
            ("Mild waiting time", "mild_wait"),
            ("Critical within 15 min", "compliance"),
            ("Doctor utilisation", "utilisation"),
            ("Longest queue seen", "max_queue"),
            ("Patients abandoned", "abandoned"),
        ]
        for index, (name, key) in enumerate(entries):
            row = ctk.CTkFrame(metrics_body, fg_color="transparent")
            row.grid(row=index // 2, column=index % 2, sticky="ew", padx=(0, 10), pady=5)
            ctk.CTkLabel(row, text=name, font=ctk.CTkFont(size=11), text_color=MUTED,
                         anchor="w").pack(fill="x")
            value = ctk.CTkLabel(row, text="--", font=ctk.CTkFont(size=19, weight="bold"),
                                 text_color=TEXT, anchor="w")
            value.pack(fill="x")
            self.metrics[key] = value
        metrics_body.grid_columnconfigure(0, weight=1)
        metrics_body.grid_columnconfigure(1, weight=1)

        self.status_label = ctk.CTkLabel(metrics_body, text="", font=ctk.CTkFont(size=11),
                                         text_color=MUTED, anchor="w")
        self.status_label.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 0))

        charts_card, charts_body = self._card(area, "Charts")
        charts_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self.figure = Figure(figsize=(6.8, 3.6), dpi=100, facecolor=CARD)
        self.figure.subplots_adjust(left=0.09, right=0.98, top=0.92, bottom=0.14, hspace=0.55)
        self.axes = [self.figure.add_subplot(2, 1, index + 1) for index in range(2)]

        titles = ["Patients waiting, by severity", "Average waiting time (cumulative)"]
        for axis, title in zip(self.axes, titles):
            axis.set_facecolor(CARD)
            axis.set_title(title, color=TEXT, fontsize=9, loc="left", pad=4)
            axis.tick_params(colors=MUTED, labelsize=7)
            for spine in axis.spines.values():
                spine.set_color(BORDER)
            axis.grid(True, color=GRID, linewidth=0.6)
            axis.set_xlabel("time (h)", color=MUTED, fontsize=7)

        self.queue_lines = [
            self.axes[0].plot([], [], color=SEVERITY_COLORS[severity], linewidth=1.4,
                              label=SEVERITY_LABELS[severity])[0]
            for severity in SEVERITIES
        ]
        legend = self.axes[0].legend(loc="upper right", fontsize=7, frameon=False)
        for text in legend.get_texts():
            text.set_color(MUTED)

        self.wait_line = self.axes[1].plot([], [], color=ACCENT, linewidth=1.5)[0]

        self.canvas = FigureCanvasTkAgg(self.figure, master=charts_body)
        self.canvas.get_tk_widget().configure(bg=CARD, highlightthickness=0)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        self.chart_t: list[float] = []
        self.chart_queue: dict[int, list[int]] = {severity: [] for severity in SEVERITIES}
        self.chart_wait: list[float] = []

    def _build_compare(self):
        area = ctk.CTkFrame(self, fg_color="transparent")
        area.grid(row=2, column=1, sticky="nsew", padx=(6, 14), pady=(6, 14))
        card, body = self._card(area, "Compare runs & answers")
        card.pack(fill="both", expand=True)

        controls = ctk.CTkFrame(body, fg_color="transparent")
        controls.pack(fill="x")
        ctk.CTkButton(controls, text="Save this run", command=self.save_run, height=30,
                      width=120, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff",
                      font=ctk.CTkFont(size=12, weight="bold")).pack(side="left")
        ctk.CTkButton(controls, text="Compare options", command=self.compare_options, height=30,
                      width=140, fg_color=CARD_ALT, hover_color=BORDER, text_color=TEXT,
                      border_width=1, border_color=BORDER,
                      font=ctk.CTkFont(size=12)).pack(side="left", padx=6)
        ctk.CTkButton(controls, text="Doctors needed", command=self.find_doctors, height=30,
                      width=130, fg_color=CARD_ALT, hover_color=BORDER, text_color=TEXT,
                      border_width=1, border_color=BORDER,
                      font=ctk.CTkFont(size=12)).pack(side="left")
        ctk.CTkButton(controls, text="Export CSV", command=self.export_runs, height=30,
                      width=110, fg_color=CARD_ALT, hover_color=BORDER, text_color=TEXT,
                      border_width=1, border_color=BORDER,
                      font=ctk.CTkFont(size=12)).pack(side="left", padx=(6, 0))
        ctk.CTkButton(controls, text="Clear", command=self.clear_runs, height=30,
                      width=70, fg_color="transparent", hover_color=CARD_ALT,
                      text_color=MUTED, border_width=1, border_color=BORDER,
                      font=ctk.CTkFont(size=12)).pack(side="left", padx=6)

        content = ctk.CTkFrame(body, fg_color="transparent")
        content.pack(fill="both", expand=True, pady=(10, 0))
        content.grid_columnconfigure(0, weight=1, minsize=480)
        content.grid_columnconfigure(1, weight=1, minsize=420)
        content.grid_rowconfigure(0, weight=1)

        self.table_frame = ctk.CTkFrame(content, fg_color="transparent")
        self.table_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        self.answer_label = ctk.CTkLabel(content, text="", justify="left", anchor="nw",
                                         wraplength=420, font=ctk.CTkFont(size=12),
                                         text_color=TEXT)
        self.answer_label.grid(row=0, column=1, sticky="nsew")

    # ------------------------------------------------------------------ state
    def _read_config(self) -> SimulationConfig:
        critical = max(0.0, self.crit_slider.get() / 100.0)
        urgent = max(0.0, self.urgent_slider.get() / 100.0)
        mild = max(0.0, 1.0 - critical - urgent)
        try:
            seed = int(self.seed_entry.get().strip())
        except ValueError:
            seed = 42
        return SimulationConfig(
            arrival_rate=float(round(self.lambda_slider.get())),
            num_doctors=int(round(self.doctors_slider.get())),
            duration_hours=float(round(self.duration_slider.get())),
            critical_prob=critical,
            urgent_prob=urgent,
            mild_prob=mild,
            seed=seed,
            scenario=SCENARIO_BY_LABEL[self.scenario_seg.get()],
            abandon_after=60.0 if self.abandon_check.get() else None,
            record_timeline=True,
        )

    def _batch_config(self) -> SimulationConfig:
        """Current settings for a result-only run (no timeline needed)."""
        return replace(self._read_config(), record_timeline=False)

    def _sync_labels(self):
        self.lambda_value.configure(text=f"{int(round(self.lambda_slider.get()))} /h")
        self.doctors_value.configure(text=f"{int(round(self.doctors_slider.get()))}")
        self.duration_value.configure(text=f"{int(round(self.duration_slider.get()))} h")
        critical = int(round(self.crit_slider.get()))
        urgent = int(round(self.urgent_slider.get()))
        mild = max(0, 100 - critical - urgent)
        self.crit_value.configure(text=f"{critical} %")
        self.urgent_value.configure(text=f"{urgent} %")
        self.mild_label.configure(text=f"Mild share: {mild} %")
        self.speed = max(1.0, float(round(self.speed_slider.get())))
        self.speed_value.configure(text=f"{self.speed:.0f} min/s")
        self.seed_entry.configure(border_color=BORDER)

        config = self._read_config()
        rho = config.traffic_intensity
        self.load_label.configure(
            text=f"Load: rho = {rho:.2f}  \u00b7  stable" if config.is_stable
            else f"Load: rho = {rho:.2f}  \u00b7  unstable (queue grows)",
            text_color=MUTED if config.is_stable else WARN)

    def _on_control_change(self):
        self._sync_labels()
        if self.simulation is None or self.stale:
            return
        self.stale = True
        if self.running:
            self.pause()
        self.play_button.configure(text="Start")
        self.status_label.configure(text="Settings changed \u00b7 press Start to run again")
        self.clock_label.configure(text=f"Clock: {self.current_time / 60:.2f} h / "
                                       f"{self.duration / 60:.0f} h  \u00b7  old run")

    # --------------------------------------------------------------- playback
    def start(self):
        self._generation += 1
        config = self._read_config()
        self._sync_labels()
        self.stale = False
        self.simulation = EmergencyRoom(config).run()
        self.result = build_result(self.simulation)
        self.frames = self.simulation.timeline
        self.frame_times = [frame["time"] for frame in self.frames]
        self.duration = config.duration_minutes
        self._prepare_charts()
        self._rebuild_doctor_cards(len(self.simulation.doctors))

        self.current_time = 0.0
        self.sim_offset = 0.0
        self.wall_start = _time.monotonic()
        self.running = True
        self.play_button.configure(text="Pause")
        self._refresh_answers()
        self._tick(self._generation)

    def toggle_play(self):
        if self.running:
            self.pause()
            return
        if self.stale or self.simulation is None or self.current_time >= self.duration - 1e-6:
            self.start()
            return
        self._generation += 1
        self.sim_offset = self.current_time
        self.wall_start = _time.monotonic()
        self.running = True
        self.play_button.configure(text="Pause")
        self._tick(self._generation)

    def pause(self):
        self._generation += 1
        if self.running:
            elapsed = _time.monotonic() - self.wall_start
            self.current_time = min(self.duration, self.sim_offset + elapsed * self.speed)
        self.running = False
        self.play_button.configure(text="Start")

    def _tick(self, generation: int):
        if generation != self._generation:
            return
        if not self.running or not self.frames or not self.winfo_exists():
            return
        elapsed = _time.monotonic() - self.wall_start
        sim_time = self.sim_offset + elapsed * self.speed

        if sim_time >= self.duration:
            sim_time = self.duration
            self.running = False
            self.play_button.configure(text="Start")

        index = max(0, bisect.bisect_right(self.frame_times, sim_time) - 1)
        self.current_time = sim_time
        self._render(index, sim_time)

        self._chart_counter = (self._chart_counter + 1) % 5
        if self._chart_counter == 0 or not self.running:
            self._update_charts(sim_time)

        if self.running:
            self.after(TICK_MS, lambda: self._tick(generation))

    # ----------------------------------------------------------------- render
    def _rebuild_doctor_cards(self, count: int):
        if count == self.doctor_cards_shown:
            return
        for child in self.doctors_grid.winfo_children():
            child.destroy()
        self.doctor_cards = []
        self.doctor_cards_shown = count

        columns = 3 if count > 4 else 2
        for index in range(count):
            card = ctk.CTkFrame(self.doctors_grid, fg_color=CARD_ALT, corner_radius=8)
            card.grid(row=index // columns, column=index % columns, padx=4, pady=4, sticky="nsew")
            self.doctors_grid.grid_columnconfigure(index % columns, weight=1)

            title = ctk.CTkLabel(card, text=f"Doctor {index + 1}", anchor="w",
                                 font=ctk.CTkFont(size=10, weight="bold"), text_color=MUTED)
            title.pack(fill="x", padx=10, pady=(7, 0))
            status = ctk.CTkLabel(card, text="Idle", anchor="w",
                                  font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT)
            status.pack(fill="x", padx=10)
            detail = ctk.CTkLabel(card, text="", anchor="w",
                                  font=ctk.CTkFont(size=10), text_color=MUTED)
            detail.pack(fill="x", padx=10, pady=(0, 6))
            self.doctor_cards.append({"title": title, "status": status, "detail": detail})

    def _draw_room(self, frame: dict):
        canvas = self.room_canvas
        canvas.delete("all")
        width, height = 300, 230
        floor = "#eef3f9"
        wall = "#94a3b8"
        canvas.create_rectangle(0, 0, width, height, fill=floor, outline="")
        canvas.create_rectangle(2, 2, width - 2, height - 2, outline=wall, width=2)
        # door opening at the bottom
        canvas.create_rectangle(width // 2 - 26, height - 3, width // 2 + 26, height + 2,
                               fill=BG, outline="")
        canvas.create_text(width // 2, height - 12, text="door", fill=MUTED,
                           font=("TkDefaultFont", 8))
        # reception desk at the top
        canvas.create_rectangle(86, 8, 214, 32, fill="#cbd5e1", outline="#64748b")
        canvas.create_text(150, 20, text="Reception", fill=MUTED,
                           font=("TkDefaultFont", 9))
        # seats in a grid
        seat_w, seat_h = 34, 26
        gap_x, gap_y = 8, 10
        cols = 5
        rows = 4
        total_width = cols * seat_w + (cols - 1) * gap_x
        start_x = (width - total_width) // 2
        start_y = 44
        seats = []
        for row in range(rows):
            for col in range(cols):
                x = start_x + col * (seat_w + gap_x)
                y = start_y + row * (seat_h + gap_y)
                seats.append((x, y))
                canvas.create_rectangle(x, y, x + seat_w, y + seat_h,
                                       fill="#ffffff", outline="#cbd5e1")
        # place patients: critical first, then urgent, then mild
        patients = []
        for severity in (CRITICAL, URGENT, MILD):
            patients.extend([severity] * frame["queue"][severity])
        for index, severity in enumerate(patients):
            if index >= len(seats):
                break
            x, y = seats[index]
            centre_x = x + seat_w // 2
            centre_y = y + seat_h // 2
            canvas.create_oval(centre_x - 9, centre_y - 9, centre_x + 9, centre_y + 9,
                               fill=SEVERITY_COLORS[severity], outline="")
        if len(patients) > len(seats):
            canvas.create_text(width // 2, height - 26,
                               text=f"+{len(patients) - len(seats)} more waiting",
                               fill=WARN, font=("TkDefaultFont", 9, "bold"))

    def _render(self, index: int, sim_time: float):
        if index >= len(self.frames):
            return
        frame = self.frames[index]

        for severity in SEVERITIES:
            count = frame["queue"][severity]
            self.queue_counts[severity].configure(text=str(count))
        self._draw_room(frame)

        for card, doctor in zip(self.doctor_cards, frame["doctors"]):
            role = "fast-track" if doctor["role"] == "fast_track" else "general"
            card["title"].configure(text=f"Doctor {doctor['id']}  \u00b7  {role}")
            if doctor["busy"]:
                color = SEVERITY_COLORS[doctor["severity"]]
                card["status"].configure(text=f"{SEVERITY_LABELS[doctor['severity']]} patient",
                                         text_color=color)
                card["detail"].configure(text=f"{doctor['elapsed']:.1f} min in treatment")
            else:
                card["status"].configure(text="Idle", text_color=MUTED)
                card["detail"].configure(text=f"free \u00b7 {doctor['treated']} treated")

        self.metrics["avg_wait"].configure(text=f"{frame['avg_wait']:.1f} min")
        for key, severity in (("crit_wait", CRITICAL), ("urgent_wait", URGENT), ("mild_wait", MILD)):
            self.metrics[key].configure(text=f"{frame['avg_wait_by_severity'][severity]:.1f} min")
        self.metrics["utilisation"].configure(text=f"{frame['utilisation'] * 100:.0f} %")

        critical_arrived = frame["arrived_by_severity"][CRITICAL]
        compliance = (100.0 * frame["within_by_severity"][CRITICAL] / critical_arrived
                      if critical_arrived else 0.0)
        self.metrics["compliance"].configure(text=f"{compliance:.0f} %")
        self.metrics["max_queue"].configure(text=str(frame["max_queue"]))
        self.metrics["abandoned"].configure(text=str(frame["abandoned"]))

        state = "running" if self.running else ("finished" if sim_time >= self.duration - 1e-6 else "paused")
        self.status_label.configure(
            text=f"{state}  \u00b7  {len(self.simulation.doctors)} doctors  \u00b7  "
                 f"{frame['arrived']} arrivals  \u00b7  {frame['treated']} treated")
        self.clock_label.configure(
            text=f"Clock: {sim_time / 60:.2f} h / {self.duration / 60:.0f} h")

    # ----------------------------------------------------------------- charts
    def _prepare_charts(self):
        frames = self.frames or []
        step = max(1, len(frames) // 1500)
        subset = frames[::step]
        if frames and subset and subset[-1] is not frames[-1]:
            subset.append(frames[-1])

        self.chart_t = [frame["time"] / 60.0 for frame in subset]
        self.chart_queue = {
            severity: [frame["queue"][severity] for frame in subset] for severity in SEVERITIES
        }
        self.chart_wait = [frame["avg_wait"] for frame in subset]

        max_queue = max((sum(frame["queue"].values()) for frame in frames), default=4)
        max_wait = max((frame["avg_wait"] for frame in frames), default=5.0)
        self.axes[0].set_ylim(0, max(3.0, max_queue * 1.15))
        self.axes[1].set_ylim(0, max(5.0, max_wait * 1.2))
        for axis in self.axes:
            axis.set_xlim(0, max(self.duration / 60.0, 0.1))

        for line in self.queue_lines:
            line.set_data([], [])
        self.wait_line.set_data([], [])
        self.canvas.draw_idle()

    def _update_charts(self, sim_time: float):
        if not self.chart_t:
            return
        hours = sim_time / 60.0
        count = bisect.bisect_right(self.chart_t, hours)
        if count < 2:
            count = min(2, len(self.chart_t))
        xs = self.chart_t[:count]

        for severity, line in zip(SEVERITIES, self.queue_lines):
            line.set_data(xs, self.chart_queue[severity][:count])
        self.wait_line.set_data(xs, self.chart_wait[:count])
        self.canvas.draw_idle()

    # -------------------------------------------------------------- compare
    def _row(self, label: str, result) -> dict:
        crit = result.by_severity[CRITICAL]
        return {
            "label": label,
            "avg": result.avg_wait,
            "crit": crit.avg_wait,
            "util": result.utilisation * 100.0,
            "comp": crit.compliance_pct,
        }

    def save_run(self):
        if self.result is None:
            return
        config = self._read_config()
        label = f"{SHORT_SCENARIO[config.scenario]} \u00b7 c={config.num_doctors}"
        self.compare_rows.append(self._row(label, self.result))
        self.compare_rows = self.compare_rows[-5:]
        self._refresh_compare()

    def compare_options(self):
        base = self._batch_config()
        options = [
            ("FIFO", replace(base, scenario=SCENARIO_FIFO)),
            ("Priority", replace(base, scenario=SCENARIO_PRIORITY)),
            ("Fast-track", replace(base, scenario=SCENARIO_FAST_TRACK)),
            ("Priority, c+1", replace(base, scenario=SCENARIO_PRIORITY,
                                      num_doctors=base.num_doctors + 1)),
        ]
        self.compare_rows = []
        for name, config in options:
            result = build_result(EmergencyRoom(config).run())
            label = f"{name} \u00b7 c={config.num_doctors}"
            self.compare_rows.append(self._row(label, result))
        self._refresh_compare()

    def find_doctors(self):
        base = self._batch_config()
        needed = None
        for doctors in range(1, 9):
            result = build_result(EmergencyRoom(replace(base, num_doctors=doctors)).run())
            crit = result.by_severity[CRITICAL]
            if crit.compliance_pct >= 95.0 and crit.avg_wait <= crit.target_minutes:
                needed = (doctors, crit.avg_wait, crit.compliance_pct)
                break
        scenario = SHORT_SCENARIO[base.scenario]
        if needed:
            doctors, wait, compliance = needed
            self.answer_text = (
                f"{doctors} doctors are enough for {scenario} at "
                f"{base.arrival_rate:.0f} patients/h: critical wait {wait:.1f} min, "
                f"{compliance:.0f} % within 15 min.")
        else:
            self.answer_text = (
                f"Even 8 doctors do not keep 95 % of critical patients within 15 min "
                f"at {base.arrival_rate:.0f} patients/h with {scenario}.")
        self._refresh_compare()

    def export_runs(self):
        if not self.compare_rows:
            messagebox.showinfo("Export CSV", "No runs saved yet. Save a run first.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="Export saved runs", defaultextension=".csv",
            initialfile="saved_runs.csv",
            filetypes=[("CSV file", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        rows = comparison_csv_rows(self.compare_rows)
        write_csv(path, rows)
        messagebox.showinfo("Export CSV", f"Saved {len(rows)} runs to {path}", parent=self)

    def clear_runs(self):
        self.compare_rows = []
        self.answer_text = ""
        self._refresh_compare()

    def _refresh_compare(self):
        for child in self.table_frame.winfo_children():
            child.destroy()

        columns = (("Run", "w"), ("Avg wait", "e"), ("Critical", "e"),
                   ("Util.", "e"), ("Crit \u2264 15", "e"))
        for col, (name, anchor) in enumerate(columns):
            ctk.CTkLabel(self.table_frame, text=name, anchor=anchor,
                         font=ctk.CTkFont(size=10, weight="bold"),
                         text_color=MUTED).grid(row=0, column=col, sticky="ew",
                                                padx=(0, 8), pady=(0, 4))
            self.table_frame.grid_columnconfigure(col, weight=0 if col == 0 else 1)

        if not self.compare_rows:
            ctk.CTkLabel(self.table_frame, anchor="w", text_color=MUTED,
                         font=ctk.CTkFont(size=11),
                         text="No runs saved yet. Save a run, or compare the four options.").grid(
                row=1, column=0, columnspan=len(columns), sticky="w", pady=(2, 0))
        else:
            best = max(self.compare_rows, key=lambda row: (row["comp"], -row["crit"]))
            for index, row in enumerate(self.compare_rows, start=1):
                highlight = row is best and len(self.compare_rows) > 1
                color = GOOD if highlight else TEXT
                values = (
                    row["label"],
                    f"{row['avg']:.1f} min",
                    f"{row['crit']:.1f} min",
                    f"{row['util']:.0f} %",
                    f"{row['comp']:.0f} %",
                )
                for col, value in enumerate(values):
                    ctk.CTkLabel(self.table_frame, text=value,
                                 anchor="w" if col == 0 else "e", text_color=color,
                                 font=ctk.CTkFont(size=11, weight="bold" if highlight else "normal")
                                 ).grid(row=index, column=col, sticky="ew", padx=(0, 8), pady=1)

        self._refresh_answers()

    def _refresh_answers(self):
        lines = []
        if self.result is not None:
            crit = self.result.by_severity[CRITICAL]
            lines.append(f"\u2022 Critical waiting time: {crit.avg_wait:.1f} min on average "
                         f"(target {crit.target_minutes:.0f} min).")
            lines.append(f"\u2022 {crit.compliance_pct:.0f} % of critical patients are seen "
                         f"within {crit.target_minutes:.0f} min.")
            lines.append(f"\u2022 Doctors are busy {self.result.utilisation * 100:.0f} % of the "
                         f"time; {self.result.total_treated} patients treated.")
        if self.answer_text:
            lines.append(f"\u2022 {self.answer_text}")
        if len(self.compare_rows) >= 2:
            best = max(self.compare_rows, key=lambda row: (row["comp"], -row["crit"]))
            lines.append(f"\u2022 Best saved option: {best['label']} \u2014 critical wait "
                         f"{best['crit']:.1f} min, {best['comp']:.0f} % within 15 min.")
        self.answer_label.configure(text="\n".join(lines) or "Run a simulation to see the answers.")

    # ------------------------------------------------------------------ close
    def _on_close(self):
        self.running = False
        self.destroy()


def run():
    app = ERApp()
    app.mainloop()


if __name__ == "__main__":
    run()
