#!/usr/bin/env python3
"""Print native ESP3 radio telegrams received over TCP."""

from __future__ import annotations

import argparse
import asyncio

from eltakobus.esp3_dispatcher import ESP3Dispatcher
from eltakobus.esp3_tcp import ESP3TCPTransport
from eltakobus.radio import RadioTelegram


async def main(host: str, port: int) -> None:
    transport = ESP3TCPTransport(host, port, reconnect=True)
    async with ESP3Dispatcher(transport) as dispatcher:
        print("Listening for ESP3 radio telegrams; press Ctrl-C to stop.")
        while True:
            packet = await dispatcher.receive_radio()
            if isinstance(packet, RadioTelegram):
                print(
                    "RORG=0x%02x sender=%s payload=%s status=0x%02x"
                    % (packet.rorg, packet.sender.hex(), packet.payload.hex(), packet.status)
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    try:
        asyncio.run(main(args.host, args.port))
    except KeyboardInterrupt:
        pass
