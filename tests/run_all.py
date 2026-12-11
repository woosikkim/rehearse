#!/usr/bin/env python3
"""Run every rehearse test script and exit non-zero if any fails or is missing.

    python3 tests/run_all.py

Stdlib only. Scripts are run in this order.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = ["test_hooks.py", "test_roles.py", "test_stdlib_only.py", "test_frame5.py"]

failed = []
for name in SCRIPTS:
    path = os.path.join(HERE, name)
    if not os.path.exists(path):
        failed.append(name)
        print(f"{name}: MISSING")
        continue
    r = subprocess.run([sys.executable, path], capture_output=True, text=True)
    tail = (r.stdout + r.stderr).strip().splitlines()
    if r.returncode != 0:
        # Print only on failure: the ralph verify gate fingerprints every output line,
        # so a passing run must stay silent.
        failed.append(name)
        print(f"{name}: FAILED")
        print("\n".join(tail[-15:]))
sys.exit(1 if failed else 0)
