"""Показать фактический вывод beam.py и код завершения в отдельном окне."""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk

base = Path(__file__).resolve().parents[1]
folder = base / "Модели"
if any((folder / f).exists() for f in ("section.frw", "beam.m3d")):
    from tempfile import mkdtemp
    folder = Path(mkdtemp(prefix="run_", dir=folder))
proc = subprocess.run([sys.executable, "-X", "utf8", "beam.py", "--kompas",
                       "--out", str(folder)], cwd=Path(__file__).parent,
                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
print(proc.stdout, flush=True)
window = tk.Tk()
window.title("beam.py  •  КОМПАС-3D  /  Семенов Богдан")
tk.Label(window, text="beam.py --kompas    /    " + str(folder.relative_to(base)),
         font=("Segoe UI", 13, "bold"), anchor="w", padx=18, pady=10,
         fg="white", bg="#184864").pack(fill="x")
tk.Label(window, text=proc.stdout.strip(), justify="left", anchor="w", padx=18,
         pady=12, font=("Consolas", 13), bg="white").pack(fill="x")
tk.Label(window, text=f"Код завершения  {proc.returncode}", anchor="w", padx=18,
         pady=6, font=("Segoe UI", 12), fg="darkred" if proc.returncode else "#14614b").pack(fill="x")
window.mainloop()
sys.exit(proc.returncode)
