"""Recompute both deadline summaries from the archived traces and SQLite files."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile


def verify_hashes(root, expected):
    for name, digest in expected.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"file differs from measured version: {name}")


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=here.parents[1],
                        help="checkout of the measured implementation")
    repo = parser.parse_args().repo.resolve()
    environment = json.loads((here / "environment.json").read_text())
    verify_hashes(here, environment["artifact_sha256"])
    results = json.loads((here / "results.json").read_text())
    verify_hashes(repo, results["source_sha256"])
    verify_hashes(repo, environment["test_sha256"])
    sys.path.insert(0, str(repo))
    from cohortguard.deadline_demo import verify

    if results["complete"] is not True or set(results["engines"]) != {"exec", "fork"}:
        raise ValueError("incomplete results")
    with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(here / "traces.zip") as archive:
        for engine in ("exec", "fork"):
            directory = Path(temp) / engine
            directory.mkdir()
            for filename in ("ledger.sqlite", "trace.json"):
                (directory / filename).write_bytes(archive.read(f"{engine}/{filename}"))
            trace = json.loads((directory / "trace.json").read_text())
            if trace["engine"] != engine or verify(directory) != results["engines"][engine]:
                raise ValueError(f"replay mismatch for {engine}")
            print(f"{engine}: archived ledger and observations reproduced the recorded result")


if __name__ == "__main__":
    main()
