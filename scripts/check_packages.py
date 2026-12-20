"""Check release contents and version parity without installing the packages."""
import json
import tarfile
import tomllib
import zipfile
from pathlib import Path

version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
wheel, = Path("dist").glob("*.whl")
source, = Path("dist").glob("*.tar.gz")
sdk, = Path("dist").glob("*.tgz")
with zipfile.ZipFile(wheel) as archive:
    assert wheel.name.startswith(f"ai_trust_framework-{version}-")
    assert "aitrust/enterprise/commercial.py" in archive.namelist()
    assert all(name.startswith(("aitrust/",f"ai_trust_framework-{version}.dist-info/"))
               for name in archive.namelist())
with tarfile.open(source) as archive:
    root = f"ai_trust_framework-{version}"
    assert f"{root}/aitrust/client.py" in archive.getnames()
    for member in archive:
        if member.isdir():
            continue
        name = member.name.removeprefix(root + "/")
        assert member.isfile() and (name.startswith(("aitrust/", "ai_trust_framework.egg-info/", "tests/"))
                                   or name in {"PKG-INFO","README.md","LICENSE","LICENSE.md",
                                               "pyproject.toml","setup.cfg","MANIFEST.in"}), name
with tarfile.open(sdk) as archive:
    manifest = json.load(archive.extractfile("package/package.json"))
    assert manifest["name"] == "@aitrust/client" and manifest["version"] == version
    assert {"package/index.js","package/index.d.ts"} <= set(archive.getnames())
    assert all(name in {"package/package.json","package/index.js","package/index.d.ts",
                        "package/README.md","package/LICENSE"} for name in archive.getnames())
print("Verified Python and npm artifacts",version)
