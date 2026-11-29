#!/usr/bin/env python3
"""Passively discover LAN gateway endpoints using mDNS."""

from __future__ import annotations

import argparse
import time

from eltakobus.lan_discovery import LanGatewayDiscovery


def main(seconds: float) -> None:
    discovery = LanGatewayDiscovery()
    discovery.start()
    try:
        time.sleep(seconds)
        for service in discovery.services:
            print(
                "%s %s %s:%d (%s)"
                % (
                    service.name,
                    service.gateway_device_type.value,
                    service.ipv4_address or "-",
                    service.port,
                    service.service_type,
                )
            )
    finally:
        discovery.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=3.0)
    args = parser.parse_args()
    main(args.seconds)
