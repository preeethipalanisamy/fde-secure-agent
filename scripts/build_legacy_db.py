#!/usr/bin/env python3
"""Rebuild data/legacy/tickets.db (deterministic)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from fde_agent.legacy.seed import build
print("built", build(pathlib.Path(__file__).resolve().parents[1] / "data" / "legacy" / "tickets.db"))
