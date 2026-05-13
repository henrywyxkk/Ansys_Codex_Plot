from __future__ import annotations

import queue
import threading
import traceback
from pathlib import Path
from tkinter import BOTH, END, LEFT, RIGHT, X, Y, filedialog, messagebox, ttk
import tkinter as tk

from .config import load_config, save_config
from .csv_parser import ParsedCsv, parse_maxwell_csv
from .labels import translate_label
from .plotter import PlotSettings, render_all


class MainWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Ansys Maxwell CSV Batch Plotter")
        self.geometry("1120x720")
        self.minsize(960, 620)

        self.config_data = load_config()
        self.paths: list[Path] = []
        self.parsed_cache: dict[Path, ParsedCsv] = {}
        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: threading.Thread | None = None

        self.output_var = tk.StringVar(value=self.config_data.last_output_dir)
        self.progress_var = tk.IntVar(value=0)

        self._build_ui()
        self.after(100, self._poll_messages)

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=10)
        top.pack(fill=X)

        ttk.Button(top, text="Add CSV Files", command=self.add_files).pack(side=LEFT, padx=(0, 6))
        ttk.Button(top, text="Add Folder", command=self.add_folder).pack(side=LEFT, padx=6)
        ttk.Button(top, text="Clear", command=self.clear_files).pack(side=LEFT, padx=6)
        ttk.Button(top, text="Preview", command=self.preview_files).pack(side=LEFT, padx=6)

        output = ttk.Frame(self, padding=(10, 0, 10, 8))
        output.pack(fill=X)
        ttk.Label(output, text="Output folder").pack(side=LEFT)
        ttk.Entry(output, textvariable=self.output_var).pack(side=LEFT, fill=X, expand=True, padx=8)
        ttk.Button(output, text="Browse", command=self.choose_output_dir).pack(side=RIGHT)

        columns = ("csv", "status", "x", "y", "cn", "en", "warnings")
        self.table = ttk.Treeview(self, columns=columns, show="headings", height=15)
        headings = {
            "csv": "CSV",
            "status": "Status",
            "x": "X Column",
            "y": "Y Columns",
            "cn": "CN PNG",
            "en": "EN PNG",
            "warnings": "Warnings",
        }
        widths = {"csv": 260, "status": 95, "x": 130, "y": 260, "cn": 180, "en": 180, "warnings": 260}
        for column in columns:
            self.table.heading(column, text=headings[column])
            self.table.column(column, width=widths[column], anchor="w")
        table_frame = ttk.Frame(self, padding=(10, 0, 10, 8))
        table_frame.pack(fill=BOTH, expand=True)
        self.table.pack(in_=table_frame, side=LEFT, fill=BOTH, expand=True)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        scrollbar.pack(side=RIGHT, fill=Y)
        self.table.configure(yscrollcommand=scrollbar.set)

        action = ttk.Frame(self, padding=(10, 0, 10, 8))
        action.pack(fill=X)
        ttk.Button(action, text="Generate PNG", command=self.generate).pack(side=LEFT)
        self.progress = ttk.Progressbar(action, maximum=1, variable=self.progress_var)
        self.progress.pack(side=LEFT, fill=X, expand=True, padx=10)

        log_frame = ttk.Frame(self, padding=(10, 0, 10, 10))
        log_frame.pack(fill=BOTH, expand=True)
        self.log = tk.Text(log_frame, height=9, wrap="word")
        self.log.pack(side=LEFT, fill=BOTH, expand=True)
        log_scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        log_scrollbar.pack(side=RIGHT, fill=Y)
        self.log.configure(yscrollcommand=log_scrollbar.set)

    def add_files(self) -> None:
        files = filedialog.askopenfilenames(
            title="Select Maxwell CSV files",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        self.add_paths([Path(file) for file in files])

    def add_folder(self) -> None:
        folder = filedialog.askdirectory(title="Select folder containing CSV files")
        if folder:
            self.add_paths(sorted(Path(folder).glob("*.csv")))

    def add_paths(self, paths: list[Path]) -> None:
        existing = {path.resolve() for path in self.paths}
        added = 0
        for path in paths:
            if path.suffix.lower() == ".csv" and path.exists() and path.resolve() not in existing:
                self.paths.append(path)
                existing.add(path.resolve())
                added += 1
        self.refresh_table()
        self.log_message(f"Added {added} CSV file(s).")

    def clear_files(self) -> None:
        self.paths.clear()
        self.parsed_cache.clear()
        self.refresh_table()
        self.log_message("File list cleared.")

    def choose_output_dir(self) -> None:
        folder = filedialog.askdirectory(title="Select output folder", initialdir=self.output_var.get() or None)
        if folder:
            self.output_var.set(folder)
            self.config_data.last_output_dir = folder
            save_config(self.config_data)
            self.refresh_table()

    def preview_files(self) -> None:
        if not self.paths:
            messagebox.showinfo("No files", "Please add CSV files first.")
            return
        self.log_message("Preview started.")
        for path in self.paths:
            try:
                self.parsed_cache[path] = parse_maxwell_csv(path)
                self.log_message(f"Preview OK: {path.name}")
            except Exception as exc:
                self.log_message(f"Preview failed: {path.name}: {exc}")
        self.refresh_table()

    def generate(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Busy", "Generation is already running.")
            return
        if not self.paths:
            messagebox.showinfo("No files", "Please add CSV files first.")
            return
        output_text = self.output_var.get().strip()
        if not output_text:
            messagebox.showinfo("No output folder", "Please choose an output folder.")
            return

        output_dir = Path(output_text)
        self.config_data.last_output_dir = str(output_dir)
        save_config(self.config_data)

        settings = PlotSettings(
            width_px=self.config_data.image_width_px,
            height_px=self.config_data.image_height_px,
            dpi=self.config_data.image_dpi,
        )
        self.progress.configure(maximum=max(len(self.paths), 1))
        self.progress_var.set(0)
        self.worker = threading.Thread(
            target=self._generate_worker,
            args=(list(self.paths), output_dir, settings),
            daemon=True,
        )
        self.worker.start()
        self.log_message("Generation started.")

    def _generate_worker(self, paths: list[Path], output_dir: Path, settings: PlotSettings) -> None:
        success = 0
        failures = 0
        total = len(paths)
        for index, path in enumerate(paths, 1):
            try:
                parsed = parse_maxwell_csv(path)
                outputs = render_all(parsed, output_dir, settings)
                success += 1
                self.messages.put(("log", f"OK: {path.name} -> {', '.join(output.name for output in outputs)}"))
                for warning in parsed.warnings:
                    self.messages.put(("log", f"Warning: {path.name}: {warning}"))
            except Exception as exc:
                failures += 1
                self.messages.put(("log", f"Failed: {path.name}: {exc}"))
            self.messages.put(("progress", (index, total)))
        self.messages.put(("done", (success, failures)))

    def refresh_table(self) -> None:
        for item in self.table.get_children():
            self.table.delete(item)
        output_dir = Path(self.output_var.get().strip()) if self.output_var.get().strip() else None
        for path in self.paths:
            parsed = self.parsed_cache.get(path)
            status = "Ready" if parsed else "Not previewed"
            x_column = translate_label(parsed.labels[parsed.x_column], "en") if parsed else ""
            y_columns = ", ".join(translate_label(parsed.labels[column], "en") for column in parsed.y_columns) if parsed else ""
            cn_name = f"{path.stem}_CN.png"
            en_name = f"{path.stem}_EN.png"
            warnings = "; ".join(parsed.warnings) if parsed else ""
            cn_out = str(output_dir / cn_name) if output_dir else cn_name
            en_out = str(output_dir / en_name) if output_dir else en_name
            self.table.insert("", END, values=(str(path), status, x_column, y_columns, cn_out, en_out, warnings))

    def _poll_messages(self) -> None:
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "log":
                    self.log_message(str(payload))
                elif kind == "progress":
                    value, total = payload  # type: ignore[misc]
                    self.progress.configure(maximum=max(int(total), 1))
                    self.progress_var.set(int(value))
                elif kind == "done":
                    success, failures = payload  # type: ignore[misc]
                    self.log_message(f"Generation finished. Success: {success}, Failed: {failures}.")
                    messagebox.showinfo("Finished", f"Success: {success}\nFailed: {failures}")
        except queue.Empty:
            pass
        self.after(100, self._poll_messages)

    def log_message(self, message: str) -> None:
        self.log.insert(END, message + "\n")
        self.log.see(END)


def main() -> int:
    try:
        window = MainWindow()
        window.mainloop()
        return 0
    except Exception:
        traceback.print_exc()
        return 1
