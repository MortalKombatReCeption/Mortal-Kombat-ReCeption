#!/usr/bin/env python3
"""
Cross-platform Mortal Kombat: ReCeption / Mod Launcher (Windows & Linux).

- Extracts MK: Deception Xbox ISO (required) via pure-Python XISO reader.
- Optionally extracts MK: Deadly Alliance Xbox ISO (and future legacy ISOs)
  to enable the patched mode with extra ported characters.
- If no extra game ISO is provided (or --mode vanilla is chosen), runs vanilla.
- Supports native 16:9 widescreen toggle.
- Launches the native PC host (mkd_pc / mkd_pc.exe) when built, or writes
  patched game files + config into the workspace.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "ssf"))
from xiso import XisoReader
from mkda_import import import_all as import_mkda_fighters


def extract_if_needed(iso_path: str, out_dir: str, label: str, force: bool = False):
    marker = os.path.join(out_dir, ".extracted_ok")
    if os.path.exists(marker) and not force:
        print(f"[{label}] Already extracted at {out_dir}")
        return
    print(f"[{label}] Extracting {iso_path} -> {out_dir} ...")
    os.makedirs(out_dir, exist_ok=True)
    with XisoReader(iso_path) as xr:
        n = xr.extract_all(
            out_dir,
            progress=lambda i, tot, rel: print(f"\r  [{i}/{tot}] {rel[:60]:<60}", end="", flush=True)
            if (i == tot or i % 25 == 0) else None,
        )
    print(f"\n[{label}] Extracted {n} files.")
    with open(marker, "w") as f:
        json.dump({"source_iso": os.path.abspath(iso_path), "files": n}, f)


def write_config(work_dir: str, mode: str, widescreen: bool, mkd_dir: str, mkda_dir: str | None):
    cfg_path = os.path.join(work_dir, "mkd_launcher.json")
    cfg = {
        "mode": mode,
        "widescreen": widescreen,
        "mkd_data": mkd_dir,
        "mkda_data": mkda_dir,
        "legacy_combo": "LT+RT+BACK",
    }
    with open(cfg_path, "w") as f:
        json.dump(cfg, f, indent=2)
    print(f"[config] Wrote {cfg_path} (mode={mode}, widescreen={widescreen})")
    return cfg_path


def find_pc_binary(work_dir: str):
    exe = "mkd_pc.exe" if sys.platform.startswith("win") else "mkd_pc"
    for cand in (
        os.path.join(ROOT, "build", "pc", exe),
        os.path.join(work_dir, exe),
        os.path.join(HERE, exe),
    ):
        if os.path.isfile(cand):
            return cand
    return None


def run_cli(args):
    work = os.path.abspath(args.work_dir)
    mkd_dir = os.path.join(work, "mkd_data")
    mkda_dir = os.path.join(work, "mkda_data") if args.mkda_iso else None

    if args.mkd_iso:
        extract_if_needed(args.mkd_iso, mkd_dir, "MK Deception", args.force_extract)
    elif not os.path.isfile(os.path.join(mkd_dir, "default.xbe")):
        sys.exit("Error: --mkd-iso is required on first run (no extracted game found).")

    if args.mkda_iso:
        extract_if_needed(args.mkda_iso, mkda_dir, "MK Deadly Alliance", args.force_extract)

    mode = args.mode
    if mode == "auto":
        mode = "patched" if (mkda_dir and os.path.isdir(mkda_dir)) else "vanilla"
    elif mode == "patched" and not (mkda_dir and os.path.isdir(mkda_dir)):
        print("[warn] Patched mode requested without --mkda-iso; falling back to vanilla.")
        mode = "vanilla"

    if mode == "patched" and mkda_dir:
        imported = import_mkda_fighters(
            os.path.join(mkda_dir, "artxbox"),
            os.path.join(mkd_dir, "art"),
        )
        print(f"[mkda_import] Imported {len(imported)} missing MKDA fighters: {imported}")

    cfg_path = write_config(work, mode, args.widescreen, mkd_dir, mkda_dir)

    if args.launch:
        pc_bin = find_pc_binary(work)
        if not pc_bin:
            sys.exit("PC binary (mkd_pc) not built yet. Build src/pc/ with CMake first.")
        subprocess.run([pc_bin, "--config", cfg_path], check=True)


def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox

    root = tk.Tk()
    root.title("Mortal Kombat: ReCeption Launcher")
    root.resizable(False, False)

    mkd_var = tk.StringVar()
    mkda_var = tk.StringVar()
    work_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "MKDeceptionPC"))
    ws_var = tk.BooleanVar(value=True)
    patched_var = tk.BooleanVar(value=True)

    def browse(var, title):
        p = filedialog.askopenfilename(title=title, filetypes=[("Xbox ISO", "*.iso"), ("All", "*.*")])
        if p:
            var.set(p)

    pad = {"padx": 8, "pady": 4}
    tk.Label(root, text="MK: Deception ISO (Required):").grid(row=0, column=0, sticky="w", **pad)
    tk.Entry(root, textvariable=mkd_var, width=42).grid(row=0, column=1, **pad)
    tk.Button(root, text="Browse", command=lambda: browse(mkd_var, "Select MK: Deception ISO")).grid(row=0, column=2, **pad)

    tk.Label(root, text="MK: Deadly Alliance ISO (Optional):").grid(row=1, column=0, sticky="w", **pad)
    tk.Entry(root, textvariable=mkda_var, width=42).grid(row=1, column=1, **pad)
    tk.Button(root, text="Browse", command=lambda: browse(mkda_var, "Select MK: Deadly Alliance ISO")).grid(row=1, column=2, **pad)

    tk.Label(root, text="Game Folder:").grid(row=2, column=0, sticky="w", **pad)
    tk.Entry(root, textvariable=work_var, width=42).grid(row=2, column=1, **pad)

    tk.Checkbutton(root, text="Patched Mode (Extra Characters — requires MKDA ISO)", variable=patched_var).grid(row=3, column=0, columnspan=2, sticky="w", **pad)
    tk.Checkbutton(root, text="Widescreen (16:9)", variable=ws_var).grid(row=4, column=0, columnspan=2, sticky="w", **pad)

    def go():
        if not mkd_var.get():
            messagebox.showerror("Missing ISO", "Please select your MK: Deception ISO.")
            return
        ns = argparse.Namespace(
            mkd_iso=mkd_var.get(),
            mkda_iso=mkda_var.get() or None,
            work_dir=work_var.get(),
            mode="patched" if patched_var.get() else "vanilla",
            widescreen=ws_var.get(),
            force_extract=False,
            launch=bool(find_pc_binary(work_var.get())),
        )
        run_cli(ns)
        messagebox.showinfo("Done", f"Prepared in {work_var.get()} (mode={ns.mode})")

    tk.Button(root, text="Extract & Launch / Prepare", command=go, width=28).grid(row=5, column=0, columnspan=3, pady=10)
    root.mainloop()


def main():
    p = argparse.ArgumentParser(description="Mortal Kombat: ReCeption / Mod Launcher")
    p.add_argument("--mkd-iso", help="Path to MK: Deception Xbox ISO")
    p.add_argument("--mkda-iso", help="Optional path to MK: Deadly Alliance Xbox ISO (enables extra characters)")
    p.add_argument("--work-dir", default=os.path.join(ROOT, "build", "pc_game"), help="Extracted game & config folder")
    p.add_argument("--mode", choices=["auto", "vanilla", "patched"], default="auto")
    p.add_argument("--widescreen", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--force-extract", action="store_true")
    p.add_argument("--launch", action="store_true", help="Launch mkd_pc after preparing")
    p.add_argument("--gui", action="store_true", help="Open Tkinter GUI")
    args = p.parse_args()

    if args.gui or (len(sys.argv) == 1):
        try:
            run_gui()
            return
        except ImportError:
            if args.gui:
                sys.exit("Tkinter is not installed; pass CLI flags (run with --help).")
            p.print_help()
            return
    run_cli(args)


if __name__ == "__main__":
    main()
