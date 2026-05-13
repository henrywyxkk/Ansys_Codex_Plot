# Ansys Maxwell CSV Batch Plotter

Windows desktop tool for batch-converting Ansys Maxwell exported CSV files into report-style PNG plots. Each CSV produces two images:

- `_CN.png`: Chinese labels, SimHei font, bold text
- `_EN.png`: English labels, Times New Roman font, bold text

The desktop interface uses Tkinter from the Python standard library so the packaged app does not depend on a fragile Qt/PySide DLL chain.

## Run From Source

Install Python 3.10 or newer, then run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m maxwell_plotter
```

## Build Windows EXE

```powershell
.\scripts\build_windows.ps1
```

The packaged program will be created as `dist\MaxwellPlotter.exe`.

If `python` is not on `PATH`, pass the full interpreter path:

```powershell
.\scripts\build_windows.ps1 -PythonExe "C:\Path\To\python.exe"
```

## CSV Recognition

The parser tries `utf-8-sig`, `gbk`, and `latin1`, skips leading Maxwell metadata rows, detects the real table header, parses units such as `Time [s]` or `Torque(N*m)`, chooses an X column automatically, and plots the remaining numeric columns as Y series.

If you have real Maxwell CSV samples, add them to a test folder and verify the preview table before generating images.
