#!/usr/bin/env python3
"""Validate that the checked-in EEP reference covers runtime metadata."""

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "docs" / "EEP_REFERENCE.md"
sys.path.insert(0, str(ROOT))

from eltakobus.eep import EEP


def validate() -> list[str]:
    text = REFERENCE.read_text(encoding="utf-8")
    errors = []
    for eep, profile in sorted(EEP.profiles().items()):
        if not re.search(r"\|\s*%s\s*\|" % re.escape(eep), text):
            errors.append("missing EEP row: %s" % eep)
        metadata = profile.get_metadata()
        if metadata.eep != eep:
            errors.append("metadata EEP mismatch: %s != %s" % (metadata.eep, eep))
        if not metadata.name or not metadata.description:
            errors.append("incomplete metadata: %s" % eep)
        field_names = [field.name for field in metadata.fields]
        if len(field_names) != len(set(field_names)):
            errors.append("duplicate metadata field: %s" % eep)
    return errors


if __name__ == "__main__":
    problems = validate()
    if problems:
        for problem in problems:
            print(problem)
        raise SystemExit(1)
    print("EEP reference covers %d registered profiles" % len(EEP.profiles()))
