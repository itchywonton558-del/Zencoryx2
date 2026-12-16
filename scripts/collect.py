#!/usr/bin/env python3
"""Collect public official data. Never sends credentials to public endpoints."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.pipeline import collect

if __name__ == "__main__":
    state = collect()
    print(f"Collected {len(state.get('schedule', []))} schedule rows, {len(state.get('markets', []))} markets, {len(state.get('results', []))} verified results.")
