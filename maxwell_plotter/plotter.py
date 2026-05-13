from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")

from matplotlib import font_manager
from matplotlib import pyplot as plt

from .csv_parser import ParsedCsv
from .labels import translate_label


@dataclass(frozen=True)
class PlotSettings:
    width_px: int = 1600
    height_px: int = 1000
    dpi: int = 200

    @property
    def figsize(self) -> tuple[float, float]:
        return (self.width_px / self.dpi, self.height_px / self.dpi)


def render_all(parsed: ParsedCsv, output_dir: Path, settings: PlotSettings | None = None) -> list[Path]:
    settings = settings or PlotSettings()
    output_dir.mkdir(parents=True, exist_ok=True)
    return [
        render_plot(parsed, output_dir, "cn", settings),
        render_plot(parsed, output_dir, "en", settings),
    ]


def render_plot(parsed: ParsedCsv, output_dir: Path, language: str, settings: PlotSettings) -> Path:
    font_family = pick_font_family(language)
    plt.rcParams["axes.unicode_minus"] = False

    suffix = "CN" if language == "cn" else "EN"
    output_path = unique_output_path(output_dir / f"{safe_stem(parsed.path.stem)}_{suffix}.png")

    fig, ax = plt.subplots(figsize=settings.figsize, dpi=settings.dpi)
    label_font = {"family": font_family, "weight": "bold", "size": 22}
    tick_font = {"family": font_family, "weight": "bold", "size": 18}

    if parsed.plot_kind == "fft":
        draw_fft_bars(ax, parsed, language)
        ax.set_xlabel("Harmonic Order" if language == "en" else "谐波次数", fontdict=label_font)
    else:
        draw_line_series(ax, parsed, language)
        ax.set_xlabel(translate_label(parsed.labels[parsed.x_column], language), fontdict=label_font)

    ax.set_ylabel(y_axis_label(parsed, language), fontdict=label_font)
    ax.set_facecolor("white")
    fig.patch.set_facecolor("white")
    ax.margins(y=0.12)

    for tick in ax.get_xticklabels() + ax.get_yticklabels():
        tick.set_fontfamily(font_family)
        tick.set_fontweight("bold")
        tick.set_fontsize(tick_font["size"])

    legend = ax.legend(
        prop={"family": font_family, "weight": "bold", "size": 18},
        frameon=False,
        loc="upper right",
    )
    if legend:
        legend.set_frame_on(False)

    for spine in ax.spines.values():
        spine.set_linewidth(1.0)
        spine.set_color("#333333")

    fig.tight_layout()
    fig.savefig(output_path, facecolor="white", bbox_inches="tight")
    plt.close(fig)
    return output_path


def draw_line_series(ax, parsed: ParsedCsv, language: str) -> None:
    if parsed.condition_columns:
        groups = parsed.data.groupby(parsed.condition_columns, sort=False, dropna=False)
        for y_column in parsed.y_columns:
            for condition_values, group in groups:
                label = series_label(parsed, y_column, condition_values, language)
                ordered = group.sort_values(parsed.x_column)
                ax.plot(ordered[parsed.x_column], ordered[y_column], linewidth=3.0, label=label)
    else:
        x = parsed.data[parsed.x_column]
        for column in parsed.y_columns:
            ax.plot(x, parsed.data[column], linewidth=3.0, label=translate_label(parsed.labels[column], language))


def draw_fft_bars(ax, parsed: ParsedCsv, language: str) -> None:
    amplitude_column = parsed.fft_amplitude_column or parsed.y_columns[0]
    if parsed.condition_columns:
        groups = list(parsed.data.groupby(parsed.condition_columns, sort=False, dropna=False))
    else:
        groups = [((), parsed.data)]

    group_count = max(len(groups), 1)
    width = min(0.38, 0.82 / group_count)
    offsets = (np.arange(group_count) - (group_count - 1) / 2) * width

    all_orders: list[float] = []
    for index, (condition_values, group) in enumerate(groups):
        clean = group[[parsed.x_column, amplitude_column]].dropna().copy()
        if clean.empty:
            continue
        max_index = clean[amplitude_column].abs().idxmax()
        fundamental_x = clean.loc[max_index, parsed.x_column]
        if not fundamental_x:
            nonzero = clean.loc[clean[parsed.x_column] != 0, parsed.x_column]
            fundamental_x = nonzero.iloc[0] if not nonzero.empty else 1
        clean["harmonic_order"] = clean[parsed.x_column] / fundamental_x
        clean = clean[(clean["harmonic_order"] >= 0) & (clean["harmonic_order"] <= 20)]
        clean = clean.sort_values("harmonic_order")
        all_orders.extend(clean["harmonic_order"].tolist())
        label = condition_label(parsed, condition_values, language) or translate_label(parsed.labels[amplitude_column], language)
        ax.bar(
            clean["harmonic_order"] + offsets[index],
            clean[amplitude_column],
            width=width,
            align="center",
            label=label,
        )

    if all_orders:
        min_order = min(all_orders)
        max_order = max(all_orders)
        ax.set_xlim(left=max(-0.75, np.floor(min_order) - 0.75), right=min(20.75, np.ceil(max_order) + 0.75))
        ax.set_xticks(np.arange(max(0, int(np.floor(min_order))), min(20, int(np.ceil(max_order))) + 1, 1))


def pick_font(preferred: str) -> str:
    names = {font.name for font in font_manager.fontManager.ttflist}
    if preferred in names:
        return preferred
    if preferred == "SimHei":
        for fallback in ("Microsoft YaHei", "SimSun", "Arial Unicode MS"):
            if fallback in names:
                return fallback
    if preferred == "Times New Roman":
        for fallback in ("Times", "DejaVu Serif"):
            if fallback in names:
                return fallback
    return "DejaVu Sans"


def pick_font_family(language: str) -> list[str]:
    if language == "cn":
        return [
            pick_font("Times New Roman"),
            pick_font("SimHei"),
            "DejaVu Sans",
        ]
    return [pick_font("Times New Roman"), "DejaVu Serif"]


def y_axis_label(parsed: ParsedCsv, language: str) -> str:
    if len(parsed.y_columns) == 1:
        return translate_label(parsed.labels[parsed.y_columns[0]], language)
    units = {parsed.labels[column].unit for column in parsed.y_columns if parsed.labels[column].unit}
    lower_names = " ".join(parsed.labels[column].name.lower() for column in parsed.y_columns)
    if "loss" in lower_names:
        base = "Loss" if language == "en" else "损耗"
    elif "torque" in lower_names:
        base = "Torque" if language == "en" else "转矩"
    elif "voltage" in lower_names:
        base = "Voltage" if language == "en" else "电压"
    elif "current" in lower_names:
        base = "Current" if language == "en" else "电流"
    elif "bz" in lower_names or "field" in lower_names:
        base = "Magnetic Flux Density" if language == "en" else "磁感应强度"
    else:
        base = translate_label(parsed.labels[parsed.y_columns[0]], language)
    if len(units) == 1:
        return f"{base} ({next(iter(units))})"
    return base


def condition_label(parsed: ParsedCsv, condition_values: object, language: str) -> str:
    if not parsed.condition_columns:
        return ""
    if not isinstance(condition_values, tuple):
        condition_values = (condition_values,)
    parts = []
    for column, value in zip(parsed.condition_columns, condition_values):
        label = parsed.labels[column]
        name = translate_label(label, language)
        if label.unit:
            name = name.replace(f" ({label.unit})", "")
        parts.append(f"{name}={format_number(value)}{(' ' + label.unit) if label.unit else ''}")
    return ", ".join(parts)


def series_label(parsed: ParsedCsv, y_column: str, condition_values: object, language: str) -> str:
    condition = condition_label(parsed, condition_values, language)
    y_label = translate_label(parsed.labels[y_column], language)
    if len(parsed.y_columns) == 1:
        return condition or y_label
    return f"{condition}, {y_label}" if condition else y_label


def format_number(value: object) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def title_for(stem: str, language: str) -> str:
    cleaned = re.sub(r"[_\-]+", " ", stem).strip()
    if language == "en":
        cleaned = re.sub(r"[\u4e00-\u9fff]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            return "Maxwell Plot"
        return cleaned.title() if cleaned.islower() else cleaned
    return cleaned


def safe_stem(stem: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip()
    return cleaned or "plot"


def unique_output_path(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(2, 10000):
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"Unable to create a unique output name for {path.name}")
