# Requires Python 3.11 or later and Git on Ubuntu or Windows.
"""Validate the public release index and all versioned assets with the Python standard library."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
GOVERNANCE = {".gitattributes", "AGENTS.md", "CLAUDE.md", "README.md", "RELEASES.json",
              ".github/workflows/check.yml", ".github/checks/releases.py"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main(base):
    records = json.loads((ROOT / "RELEASES.json").read_bytes())
    require(set(records) == {"releases"}, "Unexpected index fields")
    allowed = set(GOVERNANCE)
    versions = set()
    for record in records["releases"]:
        require(set(record) == {"version", "source_tag", "source_commit", "date", "files", "review", "trial"},
                "Unexpected release fields")
        version = record["version"]
        require(re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version) and version not in versions,
                "Duplicate or invalid version")
        versions.add(version)
        require(record["source_tag"] == "v" + version and re.fullmatch("[0-9a-f]{40}", record["source_commit"]) and record["source_commit"] != "0" * 40,
                "Source identity mismatch")
        datetime.date.fromisoformat(record["date"])
        for field in ("review", "trial"):
            evidence = record[field]
            require(set(evidence) == {"status", "evidence_sha256"} and evidence["status"] in ("historical", "passed"),
                    "Invalid evidence status")
            require((version == "2.3.3" and record["source_commit"] == "498bd528848c5016aa061c0b21e96e8731244fb9" and evidence["status"] == "historical" and evidence["evidence_sha256"] is None) or
                    (evidence["status"] == "passed" and isinstance(evidence["evidence_sha256"], str) and re.fullmatch("[0-9a-f]{64}", evidence["evidence_sha256"]) and evidence["evidence_sha256"] != "0" * 64),
                    "Invalid evidence digest")
        manifest = version + "/manifest.json"
        require(json.loads((ROOT / manifest).read_bytes()) == record, "Manifest/index mismatch")
        allowed.add(manifest)
        setup = "Liminal-Setup-v" + version + ".exe"
        require(len(record["files"]) == 2 and {f["name"] for f in record["files"]} == {setup, "CHECKSUMS.sha256"},
                "Unexpected assets")
        hashes = {}
        for asset in record["files"]:
            require(set(asset) == {"name", "sha256", "size"}, "Unexpected asset fields")
            name = version + "/" + asset["name"]
            allowed.add(name)
            path = ROOT / name
            require(path.is_file() and not path.is_symlink(), "Missing or redirected asset")
            require(isinstance(asset["size"], int) and asset["size"] == path.stat().st_size, f"Asset size mismatch: {name}")
            with path.open("rb") as stream:
                hashes[asset["name"]] = hashlib.file_digest(stream, "sha256").hexdigest()
            require(asset["sha256"] == hashes[asset["name"]], "Asset digest mismatch")
        require((ROOT / version / "CHECKSUMS.sha256").read_text("ascii").splitlines() == [hashes[setup] + "  " + setup],
                "Checksum file mismatch")
    tracked = set(subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines())
    require(tracked == allowed, "Unapproved or missing public path")
    for name in ("AGENTS.md", "CLAUDE.md"):
        require((ROOT / name).read_text("utf8").splitlines()[0].startswith("Bridge capsule: liminal-suite-windows."), "Missing public router")
    for name in tracked:
        require(not (ROOT / name).is_symlink(), "Symlink in public tree")
    if base:
        names = subprocess.check_output(["git", "ls-tree", "--name-only", base], cwd=ROOT, text=True).splitlines()
        previous = json.loads(subprocess.check_output(["git", "show", base + ":RELEASES.json"], cwd=ROOT)) if "RELEASES.json" in names else {"releases": []}
        for item in previous["releases"]:
            require(item in records["releases"], "Historical index record changed")
            subprocess.run(["git", "diff", "--quiet", base, "HEAD", "--", item["version"] + "/"], cwd=ROOT, check=True)
    print("Verified public paths, immutable version records, source identity, size and SHA-256.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
