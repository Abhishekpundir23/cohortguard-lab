"""Create a single offline crossover container, verify exports and remove its scratch volume."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from cohortguard.deadline import check
from .placement_fixture import save
from .storage_replay import score, verify

IMAGE = "sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704"
SOURCE = Path(__file__).resolve().parents[1]
MODULES = ("cohortguard", "scripts", "tests")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def create_args(output):
    args = ["create", "--pull=never", "--init", "--label", "cohortguard.lab=true",
            "--network", "none", "--read-only", "--log-driver", "none", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges=true", "--pids-limit", "64", "--memory", "256m",
            "--cpus", "1", "--workdir", "/app", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m"]
    for name in MODULES:
        args.extend(["--mount", f"type=bind,src={SOURCE / name},dst=/app/{name},readonly"])
    args.extend(["--mount", f"type=bind,src={output},dst=/out",
                 "--mount", "type=volume,dst=/store,volume-nocopy"])
    return [*args, IMAGE, "python", "-B", "-m", "scripts.storage_fixture"]


def mounts(container, output):
    raw = json.loads(docker("inspect", "--type", "container", "--format", "{{json .Mounts}}",
                            container))
    check(docker("inspect", "--type", "container", "--format", "{{.Image}}", container) == IMAGE,
          "different container image")
    return check_mounts(raw, output)


def check_mounts(raw, output):
    by_dest = {m["Destination"]: m for m in raw}
    check(len(raw) == len(by_dest) and set(by_dest) - {"/tmp"} ==
          {"/out", "/store", *("/app/" + name for name in MODULES)}, "unexpected mounts")
    if "/tmp" in by_dest:
        check(by_dest["/tmp"]["Type"] == "tmpfs", "unexpected temp mount")
    for name in MODULES:
        item = by_dest["/app/" + name]
        check(item["Type"] == "bind" and item["RW"] is False, "writable code")
    bind, volume = by_dest["/out"], by_dest["/store"]
    check(bind["Type"] == "bind" and bind["RW"] is True and
          bind["Source"].endswith(str(output.resolve())), "unexpected output path")
    check(volume["Type"] == "volume" and volume["RW"] is True and volume["Driver"] == "local"
          and re.fullmatch("[a-f0-9]{64}", volume["Name"]), "expected fresh anonymous local volume")
    return volume["Name"]


def run(output):
    output = output.resolve()
    check("," not in str(output) and "," not in str(SOURCE), "comma in mount path")
    output.mkdir()
    container = docker(*create_args(output))
    check(re.fullmatch("[a-f0-9]{64}", container), "unexpected container ID")
    # Keep resource handles local for recovery if verification or execution fails.
    (output / "container.id").write_text(container + "\n")
    scratch = mounts(container, output)
    (output / "volume.id").write_text(scratch + "\n")
    with (output / "fixture.log").open("x") as log:
        subprocess.run(["docker", "start", "--attach", container], check=True,
                       stdout=log, stderr=subprocess.STDOUT)
    status = docker("inspect", "--type", "container", "--format",
                    "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}", container)
    check(status == "exited 0 false", "container failed, retaining evidence")
    rows, details = verify(output / "run-001")
    result = score(rows)
    check(scratch == mounts(container, output), "mounts changed, retaining evidence")
    check(docker("rm", "--volumes", container) == container, "container cleanup unconfirmed")
    remaining = docker("volume", "ls", "--quiet", "--filter", "name=" + scratch).splitlines()
    check(scratch not in remaining, "trial volume still present")
    save(output / "host.json", dict(image=IMAGE, server=docker("version", "--format",
         "{{.Server.Version}}"), mounts={"/out": "bind", "/store": "anonymous local volume"},
         state=status, exported=len(rows), verified_before_removal=True, removed=True,
         setup=details["config"], repeatable=result["repeatable"]))
    print("Verified exported ledgers and removed the disposable container and volume.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new host directory on the bind filesystem")
    run(parser.parse_args().output)
