#!/usr/bin/env python3
"""Add one CVM release to the log: cvm/<release sha256>/statement.json.
Pushing it to main signs the statement (.github/workflows/sign.yml).

Usage: add-cvm-release.py BUNDLE --source-revision REV [--released YYYY-MM-DD] [--cli blackthorn]
       add-cvm-release.py --check STATEMENT
BUNDLE is what `blackthorn --mode cvm verify --save BUNDLE` wrote for a live node. Everything in the
statement but the host, the revision and the day comes from what the CLI verified in it: Intel's quote,
the config measured into it, and the entry of the owner-signed allowlist it matched. Nodes differ in
what they measure, so log each node (run `verify` until every one has answered).
REV is the commit the node's image was built from. --check only checks that a statement is under its digest."""
import argparse
import base64
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

DOMAIN = b"blackthorn cvm release v1\0"
REGISTERS = ["mrtd", "rtmr0", "rtmr1", "rtmr2", "rtmr3"]
FORMAT = "blackthorn-cvm-release/1"


def release_digest(measurements):
    raw = [bytes.fromhex(measurements[name]) for name in REGISTERS]
    if any(len(register) != 48 for register in raw):
        sys.exit("a TDX measurement is 48 bytes")
    return hashlib.sha256(DOMAIN + b"".join(raw)).hexdigest()


def quote_measurements(quote):
    """The five registers of a TDX quote: version 4, or 5 with a TDX 1.0 or 1.5 body."""
    version = int.from_bytes(quote[0:2], "little")
    if version not in (4, 5):
        sys.exit(f"a quote of version {version}")
    body = quote[48 if version == 4 else 54:]
    at = {"mrtd": 136, **{f"rtmr{i}": 328 + 48 * i for i in range(4)}}
    return {name: body[at[name]:at[name] + 48].hex() for name in REGISTERS}


def check(path):
    statement = json.load(open(path))
    digest = release_digest(statement["measurements"])
    if statement["format"] != FORMAT:
        sys.exit(f"{path}: not a CVM release")
    if not digest == statement["release_sha256"] == os.path.basename(os.path.dirname(os.path.abspath(path))):
        sys.exit(f"{path}: its measurements are of release {digest}")


def matched_entry(allowlist, measurements, config):
    """The one allowlist entry that admits these measurements with this config."""
    registers = REGISTERS[:4]
    found = [
        entry for entry in allowlist["hops"]["gpu-node"]
        if config in entry["configs"] and any(
            all(allowed[name].lower() == measurements[name] for name in registers)
            for allowed in entry["tee"].get("intel-tdx", {}).get("measurements", [])
        )
    ]
    if len(found) != 1:
        sys.exit(f"{len(found)} entries of the allowlist match this node, not one")
    return found[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bundle", nargs="?")
    parser.add_argument("--source-revision")
    parser.add_argument("--released", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    parser.add_argument("--cli", default="blackthorn")
    parser.add_argument("--check", metavar="STATEMENT")
    args = parser.parse_args()
    if args.check:
        return check(args.check)
    if not args.bundle or not re.fullmatch(r"[0-9a-f]{7,40}", args.source_revision or ""):
        parser.error("BUNDLE and --source-revision (a commit) are both needed")
    datetime.date.fromisoformat(args.released)

    # The CLI checks the owner's signature on the allowlist, Intel's and NVIDIA's on the evidence, and that they match.
    run = subprocess.run([args.cli, "verify", "--file", args.bundle, "--json"], stdout=subprocess.PIPE)
    if run.returncode:
        sys.exit("the CLI does not accept this bundle: nothing was added")
    verified = json.loads(run.stdout)
    bundle = json.load(open(args.bundle))
    evidence = bundle["evidence"]
    measurements = quote_measurements(base64.b64decode(evidence["tee"]["quote"]))
    config = base64.b64decode(evidence["config"]["canonical"])
    config_sha256 = hashlib.sha256(config).hexdigest()
    if (measurements["mrtd"], config_sha256) != (verified["hop"]["mrtd"], verified["hop"]["config_id"]):
        sys.exit("the bundle does not read as the CLI read it: nothing was added")

    text = bundle["allowlist"]["text"]
    gpus = matched_entry(json.loads(text), measurements, config_sha256)["accelerators"]["nvidia-cc"]
    digest = release_digest(measurements)
    statement = {
        "format": FORMAT,
        "release_sha256": digest,
        "hosts": [bundle["host"].removeprefix("https://").rstrip("/")],
        "tee": "intel-tdx",
        "measurements": measurements,
        "config_sha256": config_sha256,
        "gpus": {"count": gpus["count"], "driver": gpus["driver"], "vbios": gpus["vbios"]},
        "models": [
            {
                "model": unit["model"],
                "revision": unit["revision"],
                "weights_manifest_sha256": unit["weights"]["manifest_sha256"],
                "weights_verity_roothash": unit["weights"]["verity_roothash"],
                "image": unit["image"],
            }
            for _, unit in sorted(json.loads(config)["models"]["units"].items())
        ],
        "allowlist": {
            "version": verified["allowlist_version"],
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
        },
        "source_revision": args.source_revision,
        "released": args.released,
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cvm", digest)
    if os.path.exists(os.path.join(out, "statement.json")):
        sys.exit(f"cvm/{digest} is in the log already")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "statement.json"), "w") as f:
        json.dump(statement, f, indent=2)
        f.write("\n")
    print(f"cvm/{digest}")


if __name__ == "__main__":
    main()
