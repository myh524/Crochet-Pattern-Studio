"""Run from the Studio checkout root. All generated evidence stays local."""
import argparse
import contextlib
import os
from pathlib import Path
import subprocess
import sys
import threading

from serve import D, SDK, server

A = D / "assembled"
PIN = "6b5b6d9fa429ed46577dc483351abf570876d141"
STEPS = {
    "atlas": [(D/"make.py",), (D/"audit.py",), (D/"accept.py",)],
    "controls": [(A/"controls.py",), (A/"controls.py","free"), (A/"interface.py",)],
    "fit": [(A/"dress.py",), (A/"release.py","fit7")],
    "regress": [(A/"regress.py",)],
    "verify": [(A/"audit_final.py",), (D/"verify.py",)],
}

def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("stage", choices=["all","serve",*STEPS])
    args = arg.parse_args()
    if not __debug__ or os.environ.get("PYTHONOPTIMIZE"):
        raise RuntimeError("Checks require Python assertions")
    if Path.cwd().resolve() != D.parents[2]:
        raise RuntimeError("Run from the Studio checkout root")
    os.environ.update(PYTHONPATH=".",PYTHONUTF8="1")
    os.environ.setdefault("STUDIO_PYTHON",sys.executable)
    tip = subprocess.check_output(["git","-C",SDK,"rev-parse","HEAD"],text=True).strip()
    if tip != PIN:
        raise RuntimeError(f"Expected SDK {PIN}, got {tip}. Use a separate checkout.")
    subprocess.run(["git","-C",SDK,"diff","--quiet","HEAD","--","src","index.html"],check=True)
    with contextlib.ExitStack() as stack:
        for assembled in (False,True):
            srv = stack.enter_context(server(assembled))
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            stack.callback(srv.shutdown)
        if args.stage=="serve":
            threading.Event().wait()
        for stage, jobs in STEPS.items():
            if args.stage not in ("all",stage):
                continue
            for path,*opts in jobs:
                print(stage,path.relative_to(D),*opts,flush=True)
                subprocess.run([sys.executable,"-u",path,*opts],check=True)

if __name__ == "__main__":
    main()
