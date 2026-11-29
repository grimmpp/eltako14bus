#!/usr/bin/env python3
"""Read one discovery response from a local ESP2 serial gateway.

Install the optional transport dependencies first::

    python -m pip install 'eltako14bus[serial]'
"""

from __future__ import annotations

import argparse
import asyncio

from eltakobus.message import EltakoDiscoveryReply, EltakoDiscoveryRequest
from eltakobus.serial import RS485SerialInterfaceV2


async def main(device: str, baudrate: int) -> None:
    bus = RS485SerialInterfaceV2(device, baud_rate=baudrate, auto_reconnect=True)
    bus.start()
    try:
        await asyncio.to_thread(bus.is_serial_connected.wait)
        reply = await bus.exchange(EltakoDiscoveryRequest(1), EltakoDiscoveryReply)
        print(reply)
    finally:
        bus.stop()
        await asyncio.to_thread(bus.join, 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="serial device, e.g. /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=57600)
    args = parser.parse_args()
    asyncio.run(main(args.device, args.baudrate))
