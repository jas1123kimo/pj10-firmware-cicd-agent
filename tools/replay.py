"""Re-run four synthetic upstream demos and export the inputs used by PJ10."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PINS = {
    "pj6": ("pj6-nand-spec-intelligence", "f75d066e41a373447f4e63b7a3589e34b83b90ff"),
    "pj7": ("pj7-nand-enablement-agent", "460b3ffaf054030e9c5614f30dca9a6a66c45fd6"),
    "pj8": ("pj8AI-Controller-Firmware-Porting", "6d261d41f5092705e6db27226608b365f1be01f0"),
    "pj9": ("pj9-project-knowledge-agent", "645a408cf389c62c40ddc9cb80669903cbb7dc7b"),
}


def checkout(root):
    for key, (repo, sha) in PINS.items():
        dest = root / key
        subprocess.run(["git", "init", "-q", str(dest)], check=True)
        url = f"https://github.com/jas1123kimo/{repo}.git"
        subprocess.run(["git", "-C", dest, "fetch", "-q", "--depth=1", url, sha], check=True)
        subprocess.run(["git", "-C", dest, "checkout", "-q", "--detach", sha], check=True)


def replay(sources, work):
    def run(key, *args):
        subprocess.run([sys.executable, "main.py", *args], cwd=sources / key,
                       check=True, stdout=subprocess.DEVNULL, timeout=120)

    profile = work / "micron.json"
    run("pj6", "extract", "data/micron_demo.txt", "--out", profile)
    run("pj7", profile, "--out", work / "enablement")
    run("pj8", "--out", work / "port")
    run("pj9", "--out", work / "matrix")

    def trace(stage):
        path, = (work / stage).glob("run-*/trace.json")
        return json.loads(path.read_text(encoding="utf-8"))

    fields = json.loads(profile.read_text(encoding="utf-8"))["fields"]
    port = trace("port")["summary"]
    matrix = trace("matrix")
    row, = [r for r in matrix["rows"] if r["requirement"]["id"] == "R2"]
    req = row["requirement"]
    if (req["feature"] != "dma_transfer" or req["unit"] != "bytes" or row["status"] != "adapt"
            or port["unexpected_failures"]):
        raise ValueError("upstream data does not support the demo")
    history = row["candidates"][0]
    return {
        "nand_model": fields["model"]["value"],
        "verified_profiles": trace("enablement")["verified"],
        "port_manual_review": port["manual"],
        "dma": {"controller": matrix["controller"], "requirement": req["id"],
                "baseline_bytes": history["evidence"]["firmware"]["value"],
                "target_bytes": req["minimum"], "known_issues": [i["id"] for i in history["issues"]]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="use local pj6, pj7, pj8, pj9 folders")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        sources = args.sources.resolve() if args.sources else work
        if not args.sources:
            checkout(sources)
        result = replay(sources, work)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
