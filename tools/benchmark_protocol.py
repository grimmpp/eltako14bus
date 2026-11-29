#!/usr/bin/env python3
"""Measure reproducible parser and virtual reconnect baselines.

This is intentionally a benchmark, not a pass/fail performance test. Run it
on the target Python version and hardware class before comparing results.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eltakobus.esp2_frame import ESP2FrameParser  # noqa: E402
from eltakobus.esp3_frame import ESP3Frame, ESP3FrameParser  # noqa: E402
from eltakobus.message import ESP2Message  # noqa: E402
from eltakobus.virtual_bus import VirtualBus  # noqa: E402


def _measure(parser, payload: bytes, frames: int) -> float:
    started = time.perf_counter()
    for _ in range(frames):
        parser.feed(payload)
    return time.perf_counter() - started


def run(frames: int) -> dict[str, float | int]:
    if frames < 1:
        raise ValueError("frames must be positive")
    esp2_wire = ESP2Message(bytes(11)).serialize()
    esp3_wire = ESP3Frame(1, b"\x01" + bytes(10), bytes(7)).to_bytes()
    esp2_seconds = _measure(ESP2FrameParser(), esp2_wire, frames)
    esp3_seconds = _measure(ESP3FrameParser(), esp3_wire, frames)

    virtual = VirtualBus()
    started = time.perf_counter()
    for _ in range(frames):
        virtual.disconnect()
        virtual.reconnect()
    reconnect_seconds = time.perf_counter() - started
    return {
        "frames": frames,
        "esp2_seconds": esp2_seconds,
        "esp2_frames_per_second": frames / esp2_seconds,
        "esp3_seconds": esp3_seconds,
        "esp3_frames_per_second": frames / esp3_seconds,
        "virtual_reconnect_seconds": reconnect_seconds,
        "virtual_reconnects_per_second": frames / reconnect_seconds,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=10000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run(args.frames)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for name, value in result.items():
            print(f"{name}: {value}")


if __name__ == "__main__":
    main()
