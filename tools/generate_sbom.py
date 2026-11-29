#!/usr/bin/env python3
"""Generate a small SPDX 2.3 SBOM from setup.py and installed metadata.

The script uses only the standard library. It records declared dependency
constraints even when an optional package is not installed; installed
versions and license metadata are added when available.
"""

from __future__ import annotations

import ast
import datetime as dt
import importlib.metadata as metadata
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "SBOM.spdx.json"


def package_version() -> str:
    tree = ast.parse((ROOT / "setup.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "setup":
            for keyword in node.keywords:
                if keyword.arg == "version":
                    return ast.literal_eval(keyword.value)
    raise RuntimeError("setup.py does not define a literal package version")


def declared_dependencies() -> dict[str, list[str]]:
    tree = ast.parse((ROOT / "setup.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "extras_require":
                    extras = ast.literal_eval(node.value)
                    development = []
                    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if line and not line.startswith("#"):
                            development.append(line)
                    extras["development"] = development
                    extras["build-system"] = ["setuptools>=61"]
                    return extras
    raise RuntimeError("setup.py does not define extras_require")


def package_name(requirement: str) -> str:
    return re.split(r"\s|[<>=!~\[]", requirement, maxsplit=1)[0]


def component(name: str, constraint: str, relationship: str) -> dict:
    try:
        distribution = metadata.distribution(name)
        version = distribution.version
        license_name = distribution.metadata.get("License") or "NOASSERTION"
        homepage = distribution.metadata.get("Home-page") or "NOASSERTION"
        installed = True
    except metadata.PackageNotFoundError:
        version = constraint
        license_name = "NOASSERTION (not installed)"
        homepage = "NOASSERTION"
        installed = False
    return {
        "SPDXID": "SPDXRef-Package-" + re.sub(r"[^A-Za-z0-9.-]", "-", name),
        "name": name,
        "versionInfo": version,
        "downloadLocation": homepage,
        "licenseConcluded": license_name,
        "licenseDeclared": license_name,
        "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl", "referenceLocator": "pkg:pypi/" + name.lower().replace("_", "-") + "@" + version if installed else "pkg:pypi/" + name.lower().replace("_", "-")}],
        "comment": "declared via setup.py extra %s; installed=%s" % (relationship, installed),
    }


def main() -> None:
    version = package_version()
    extras = declared_dependencies()
    packages = {}
    relationships = []
    root_id = "SPDXRef-Package-eltako14bus"
    for extra, requirements in extras.items():
        for requirement in requirements:
            name = package_name(requirement)
            packages[name] = component(name, requirement, extra)
            relationships.append({
                "spdxElementId": root_id,
                "relationshipType": "DEPENDS_ON",
                "relatedSpdxElement": packages[name]["SPDXID"],
                "comment": "optional extra [%s], constraint %s" % (extra, requirement),
            })
    document = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "eltako14bus dependency SBOM",
        "documentNamespace": "https://github.com/grimmpp/eltako14bus/sbom/" + version,
        "creationInfo": {
            "created": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "creators": ["Tool: tools/generate_sbom.py"],
        },
        "packages": [{
            "SPDXID": root_id,
            "name": "eltako14bus",
            "versionInfo": version,
            "downloadLocation": "https://github.com/grimmpp/eltako14bus",
            "licenseConcluded": "LGPL-3.0-or-later",
            "licenseDeclared": "LGPL-3.0-or-later",
        }] + sorted(packages.values(), key=lambda item: item["name"].lower()),
        "relationships": relationships,
    }
    OUTPUT.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
