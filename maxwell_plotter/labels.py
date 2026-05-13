from __future__ import annotations

import re
from dataclasses import dataclass


QUANTITY_MAP = {
    "irms": ("Irms", "Irms"),
    "nr": ("Nr", "Nr"),
    "time": ("Time", "时间"),
    "freq": ("Frequency", "频率"),
    "frequency": ("Frequency", "频率"),
    "position": ("Position", "位置"),
    "distance": ("Distance", "距离"),
    "angle": ("Angle", "角度"),
    "torque": ("Torque", "转矩"),
    "force": ("Force", "力"),
    "current": ("Current", "电流"),
    "voltage": ("Voltage", "电压"),
    "flux": ("Flux", "磁通"),
    "flux linkage": ("Flux Linkage", "磁链"),
    "inductance": ("Inductance", "电感"),
    "resistance": ("Resistance", "电阻"),
    "speed": ("Nr", "Nr"),
    "power": ("Power", "功率"),
    "loss": ("Loss", "损耗"),
    "core loss": ("Core Loss", "铁耗"),
    "coreloss": ("Core Loss", "铁耗"),
    "coreloss rotor": ("Rotor Core Loss", "转子铁耗"),
    "coreloss stator": ("Stator Core Loss", "定子铁耗"),
    "winding loss": ("Winding Loss", "绕组损耗"),
    "efficiency": ("Efficiency", "效率"),
    "field": ("Field", "场强"),
    "b": ("B", "磁感应强度"),
    "bz": ("B", "气隙磁密"),
    "h": ("H", "磁场强度"),
    "inducedvoltage phasea inducedvoltage phaseb 2": ("Line Back EMF", "线反电势"),
    "moving1 torque": ("Torque", "转矩"),
    "avg moving1 torque": ("Average Torque", "平均转矩"),
}

UNIT_ALIASES_CN = {
    "s": "s",
    "sec": "s",
    "ms": "ms",
    "hz": "Hz",
    "khz": "kHz",
    "rpm": "rpm",
    "deg": "deg",
    "degree": "deg",
    "n*m": "Nm",
    "newtonmeter": "Nm",
    "nm": "Nm",
    "a": "A",
    "v": "V",
    "w": "W",
    "ohm": "ohm",
}


@dataclass(frozen=True)
class ColumnLabel:
    raw: str
    name: str
    unit: str

    @property
    def display_name(self) -> str:
        if self.unit:
            return f"{self.name} ({self.unit})"
        return self.name


def split_column_label(raw: object) -> ColumnLabel:
    text = str(raw).strip().strip('"').strip("'")
    text = re.sub(r"\s+", " ", text)
    unit = ""
    name = text

    match = re.search(r"^(?P<name>.*?)\s*[\[\(]\s*(?P<unit>[^\]\)]+)\s*[\]\)]\s*$", text)
    if match:
        name = match.group("name").strip()
        unit = match.group("unit").strip()

    if not unit:
        parts = text.rsplit(" ", 1)
        if len(parts) == 2 and re.fullmatch(r"[A-Za-z%/*^.\-0-9]+", parts[1]):
            name, unit = parts[0].strip(), parts[1].strip()

    return ColumnLabel(raw=text, name=name or text, unit=normalize_unit(unit))


def normalize_unit(unit: str) -> str:
    compact = unit.strip()
    if not compact:
        return ""
    key = compact.lower().replace(" ", "")
    return UNIT_ALIASES_CN.get(key, compact)


def translate_label(label: ColumnLabel, language: str) -> str:
    name = normalize_quantity_name(label.name, language)
    unit = infer_unit(label, name)
    if unit:
        return f"{name} ({unit})"
    return name


def infer_unit(label: ColumnLabel, normalized_name: str) -> str:
    if label.unit:
        return label.unit
    raw_key = label.name.lower().strip()
    if raw_key in {"bz", "b"} or normalized_name in {"B", "气隙磁密", "磁感应强度"}:
        return "T"
    return ""


def normalize_quantity_name(name: str, language: str) -> str:
    clean = re.sub(r"^FFT\s+", "", name, flags=re.IGNORECASE)
    clean = re.sub(r"avg\s*\((.*?)\)", r"avg \1", clean, flags=re.IGNORECASE)
    clean = clean.replace("(InducedVoltage(PhaseA)- InducedVoltage(PhaseB))/2", "inducedvoltage phasea inducedvoltage phaseb 2")
    clean = clean.replace("Moving1.Torque", "moving1 torque")
    clean = re.sub(r"[_\-./()]+", " ", clean).strip()
    clean = re.sub(r"\s+", " ", clean)
    key = clean.lower()

    if key in QUANTITY_MAP:
        english, chinese = QUANTITY_MAP[key]
        return chinese if language == "cn" else english

    for token, (english, chinese) in sorted(QUANTITY_MAP.items(), key=lambda item: len(item[0]), reverse=True):
        if re.search(rf"\b{re.escape(token)}\b", key):
            return chinese if language == "cn" else english

    if language == "en":
        return clean.title() if clean.islower() else clean
    return clean
