"""Require a real SBOM and reject fixable critical dependency findings."""
import json
from pathlib import Path

sbom = json.loads(Path("sbom.spdx.json").read_text())
if not sbom.get("packages") or not sbom.get("spdxVersion", "").startswith("SPDX-"):
    raise SystemExit("missing package inventory")
results = json.loads(Path("trivy.json").read_text())["Results"]
if not results or not any(row.get("Class") == "os-pkgs" for row in results):
    raise SystemExit("missing base image analysis")
critical = [v for row in results for v in row.get("Vulnerabilities", [])
            if v["Severity"] == "CRITICAL" and v.get("FixedVersion")]
print(f"SBOM packages: {len(sbom['packages'])}. Fixable critical findings: {len(critical)}")
if critical:
    raise SystemExit("update dependencies before publishing")
