#!/usr/bin/env python3
"""Decode one captured ESP2 telegram with a selected EEP.

Example::

    python -m examples.decode_eep A5-14-0A a55a000700000000010203040000

The input is the complete serialized ESP2 telegram as hexadecimal text.
"""

from __future__ import annotations

import argparse

from eltakobus.eep import EEP
from eltakobus.message import ESP2Message, prettify


def main(eep_name: str, hexadecimal: str) -> None:
    profile = EEP.find(eep_name.upper())
    message = prettify(ESP2Message.parse(bytes.fromhex(hexadecimal)))
    decoded = profile.decode_message(message)
    print("EEP:", profile.get_metadata().eep)
    print("Profile:", profile.get_metadata().name)
    for field in profile.get_metadata().fields:
        if hasattr(decoded, field.name):
            print("%s: %r" % (field.name, getattr(decoded, field.name)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("eep", help="EEP in RORG-FUNC-TYPE form, e.g. A5-14-0A")
    parser.add_argument("telegram", help="complete serialized ESP2 telegram as hex")
    args = parser.parse_args()
    main(args.eep, args.telegram)
