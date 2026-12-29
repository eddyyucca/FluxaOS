#!/usr/bin/env python3
"""Ubah daftar paket image (TSV: nama, versi, arsitektur) menjadi SBOM SPDX 2.3 (JSON).

Pemakaian: python3 tools/sbom.py out/fluxa-os-<versi>-amd64.packages.tsv > out/....spdx.json
"""
import datetime as dt
import hashlib
import json
import pathlib
import re
import sys

src = pathlib.Path(sys.argv[1])
name = src.name.replace(".packages.tsv", "")
rows = [l.split("\t") for l in src.read_text().splitlines() if l.count("\t") == 2]


def spdx_id(text):
    return "SPDXRef-Package-" + re.sub(r"[^A-Za-z0-9.-]", "-", text)


doc = {
    "spdxVersion": "SPDX-2.3",
    "dataLicense": "CC0-1.0",
    "SPDXID": "SPDXRef-DOCUMENT",
    "name": name,
    "documentNamespace": f"https://os.fluxa.co.id/spdx/{name}-{hashlib.sha256(src.read_bytes()).hexdigest()[:16]}",
    "creationInfo": {"created": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "creators": ["Organization: Fluxa Tritama Indonesia", "Tool: fluxa-os-tools-sbom"]},
    "packages": [{
        "name": pkg, "SPDXID": spdx_id(f"{pkg}-{arch}"), "versionInfo": ver, "supplier": "NOASSERTION",
        "downloadLocation": "NOASSERTION", "filesAnalyzed": False,
        "licenseConcluded": "NOASSERTION", "licenseDeclared": "NOASSERTION", "copyrightText": "NOASSERTION",
        "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl",
                          "referenceLocator": f"pkg:deb/ubuntu/{pkg}@{ver}?arch={arch}"}],
    } for pkg, ver, arch in rows],
}
doc["relationships"] = [{"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES",
                         "relatedSpdxElement": p["SPDXID"]} for p in doc["packages"]]
json.dump(doc, sys.stdout, indent=1)
