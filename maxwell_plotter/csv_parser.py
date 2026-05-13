from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd

from .labels import ColumnLabel, split_column_label


ENCODINGS = ("utf-8-sig", "gbk", "latin1")
X_NAME_HINTS = (
    "time",
    "freq",
    "frequency",
    "position",
    "distance",
    "angle",
    "degree",
    "rpm",
    "speed",
)


@dataclass
class ParsedCsv:
    path: Path
    encoding: str
    header_row: int
    data: pd.DataFrame
    labels: dict[str, ColumnLabel]
    x_column: str
    y_columns: list[str]
    condition_columns: list[str]
    plot_kind: str
    fft_amplitude_column: str | None
    warnings: list[str]


def parse_maxwell_csv(path: Path) -> ParsedCsv:
    path = Path(path)
    last_error: Exception | None = None
    for encoding in ENCODINGS:
        try:
            lines = path.read_text(encoding=encoding).splitlines()
            header_row = detect_header_row(lines)
            if header_row is None:
                raise ValueError("No usable table header was found.")
            delimiter = detect_delimiter(lines[header_row])
            df = read_table(path, encoding, header_row, delimiter)
            df = clean_dataframe(df)
            if df.empty:
                raise ValueError("The CSV did not contain usable numeric data.")

            labels = {column: split_column_label(column) for column in df.columns}
            numeric_columns = numeric_column_names(df)
            if len(numeric_columns) < 2:
                raise ValueError("At least two numeric columns are required.")

            plot_kind = "fft" if is_fft_table(path, numeric_columns, labels) else "line"
            if plot_kind == "fft":
                x_column = choose_fft_axis_column(numeric_columns, labels)
                amplitude_column = choose_fft_amplitude_column(numeric_columns, labels, x_column)
                condition_columns = choose_condition_columns(df, numeric_columns, labels, protected={x_column, amplitude_column})
                y_columns = [amplitude_column]
            else:
                x_column = choose_x_column(df, numeric_columns, labels)
                condition_columns = choose_condition_columns(df, numeric_columns, labels, protected={x_column})
                y_columns = [column for column in numeric_columns if column not in {x_column, *condition_columns}]
                amplitude_column = None
            if not y_columns:
                raise ValueError("No usable Y column was found.")
            warnings = build_warnings(df, labels, x_column, y_columns, condition_columns, plot_kind)
            return ParsedCsv(
                path=path,
                encoding=encoding,
                header_row=header_row,
                data=df,
                labels=labels,
                x_column=x_column,
                y_columns=y_columns,
                condition_columns=condition_columns,
                plot_kind=plot_kind,
                fft_amplitude_column=amplitude_column,
                warnings=warnings,
            )
        except Exception as exc:
            last_error = exc

    raise ValueError(f"Unable to parse {path.name}: {last_error}")


def detect_header_row(lines: Iterable[str]) -> int | None:
    best_row: int | None = None
    best_score = -1
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        cells = parse_line(line)
        if len(cells) < 2:
            continue
        non_empty = [cell for cell in cells if cell.strip()]
        if len(non_empty) < 2:
            continue
        score = len(non_empty)
        score += sum(2 for cell in non_empty if has_unit(cell))
        score += sum(1 for cell in non_empty if re.search(r"[A-Za-z\u4e00-\u9fff]", cell))
        score -= sum(1 for cell in non_empty if is_number_like(cell))
        if score > best_score:
            best_score = score
            best_row = index

    return best_row


def parse_line(line: str) -> list[str]:
    delimiter = detect_delimiter(line)
    try:
        return next(csv.reader([line], delimiter=delimiter))
    except Exception:
        return [part.strip() for part in line.split(delimiter)]


def detect_delimiter(header_line: str) -> str:
    candidates = [",", "\t", ";"]
    return max(candidates, key=lambda delimiter: header_line.count(delimiter))


def has_unit(value: str) -> bool:
    return bool(re.search(r"[\[\(][^\]\)]+[\]\)]", value))


def is_number_like(value: str) -> bool:
    value = value.strip()
    if not value:
        return False
    try:
        float(value)
        return True
    except ValueError:
        return False


def read_table(path: Path, encoding: str, header_row: int, delimiter: str) -> pd.DataFrame:
    return pd.read_csv(
        path,
        encoding=encoding,
        header=header_row,
        sep=delimiter,
        skip_blank_lines=False,
    )


def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(axis=1, how="all").dropna(axis=0, how="all")
    df.columns = make_unique_columns([str(column).strip() for column in df.columns])
    for column in df.columns:
        if df[column].dtype == object:
            cleaned = (
                df[column]
                .astype(str)
                .str.strip()
                .str.replace(",", "", regex=False)
                .str.replace("\u2212", "-", regex=False)
            )
            df[column] = cleaned
    return df


def make_unique_columns(columns: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for column in columns:
        base = column or "Column"
        count = seen.get(base, 0)
        seen[base] = count + 1
        result.append(base if count == 0 else f"{base}_{count + 1}")
    return result


def numeric_column_names(df: pd.DataFrame) -> list[str]:
    numeric: list[str] = []
    for column in df.columns:
        converted = pd.to_numeric(df[column], errors="coerce")
        valid_ratio = converted.notna().mean()
        if valid_ratio >= 0.6:
            df[column] = converted
            numeric.append(column)
    return numeric


def choose_x_column(df: pd.DataFrame, numeric_columns: list[str], labels: dict[str, ColumnLabel]) -> str:
    scored: list[tuple[float, str]] = []
    for index, column in enumerate(numeric_columns):
        series = pd.to_numeric(df[column], errors="coerce").dropna()
        if series.empty:
            continue
        lower_name = labels[column].name.lower()
        score = 0.0
        score += max(0, 10 - index)
        score += 40 if any(hint in lower_name for hint in X_NAME_HINTS) else 0
        score += 25 if series.is_monotonic_increasing else 0
        score += 10 if series.nunique() >= max(3, int(len(series) * 0.7)) else 0
        score -= 35 if series.nunique() <= 2 else 0
        score -= 20 if series.duplicated().any() and not any(hint in lower_name for hint in X_NAME_HINTS) else 0
        scored.append((score, column))

    if not scored:
        return numeric_columns[0]
    return sorted(scored, key=lambda item: item[0], reverse=True)[0][1]


def is_fft_table(path: Path, numeric_columns: list[str], labels: dict[str, ColumnLabel]) -> bool:
    if "fft" in path.stem.lower():
        return True
    return any(labels[column].name.lower().strip().startswith("fft") for column in numeric_columns)


def choose_fft_axis_column(numeric_columns: list[str], labels: dict[str, ColumnLabel]) -> str:
    for column in numeric_columns:
        name = labels[column].name.lower()
        if "fft" in name and any(token in name for token in ("time", "distance", "freq", "frequency")):
            return column
    for column in numeric_columns:
        name = labels[column].name.lower()
        if any(token in name for token in ("time", "distance", "freq", "frequency")):
            return column
    return numeric_columns[-2] if len(numeric_columns) >= 2 else numeric_columns[0]


def choose_fft_amplitude_column(
    numeric_columns: list[str],
    labels: dict[str, ColumnLabel],
    x_column: str,
) -> str:
    candidates = [column for column in numeric_columns if column != x_column]
    fft_candidates = [
        column
        for column in candidates
        if "fft" in labels[column].name.lower()
        and not any(token in labels[column].name.lower() for token in ("time", "distance", "freq", "frequency"))
    ]
    if fft_candidates:
        return fft_candidates[-1]
    return candidates[-1]


def choose_condition_columns(
    df: pd.DataFrame,
    numeric_columns: list[str],
    labels: dict[str, ColumnLabel],
    protected: set[str],
) -> list[str]:
    condition_columns: list[str] = []
    row_count = len(df)
    for column in numeric_columns:
        if column in protected:
            continue
        name = labels[column].name.lower()
        if any(token in name for token in ("time", "distance", "fft")):
            continue
        unique_count = df[column].nunique(dropna=True)
        if unique_count <= 1:
            condition_columns.append(column)
            continue
        if unique_count <= max(12, int(row_count * 0.4)) and df[column].duplicated().any():
            condition_columns.append(column)
    return condition_columns


def build_warnings(
    df: pd.DataFrame,
    labels: dict[str, ColumnLabel],
    x_column: str,
    y_columns: list[str],
    condition_columns: list[str],
    plot_kind: str,
) -> list[str]:
    warnings: list[str] = []
    untranslated = [labels[column].name for column in [x_column, *y_columns] if not re.search(r"[A-Za-z\u4e00-\u9fff]", labels[column].name)]
    if untranslated:
        warnings.append("Some column labels may need manual naming.")
    if len(y_columns) > 8:
        warnings.append("Many Y columns were detected; the legend may be crowded.")
    if df[x_column].duplicated().any() and not condition_columns:
        warnings.append("The detected X column contains duplicate values.")
    if condition_columns:
        warnings.append(
            "Detected condition columns: "
            + ", ".join(labels[column].display_name for column in condition_columns)
        )
    if plot_kind == "fft":
        warnings.append("FFT table detected; the largest amplitude is treated as the 1st harmonic.")
    return warnings
