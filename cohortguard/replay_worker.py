"""Honest arithmetic workload for reset-cost experiments, not a hostile sandbox.

Groundhog is loaded from an independently built upstream checkout. The fork
template never reads input; only its children do. This fixture does not harden
fork children against attacking the template or faking protocol messages.
Security enforcement demonstrations use the separately isolated Docker worker.
"""
import ctypes
import faulthandler
import json
import os
import resource
import sys
import time


REPORT_MODULE = None
REPORT_STATE_KIB = None


def calculate(work):
    value = 0
    for index in range(work * 5000):
        value += (index * 17 + 31) % 65521
    return value


def emit(value):
    print(json.dumps(value, separators=(",", ":")), flush=True)


def loop(reset):
    retained = {}
    fixtures = {}
    if reset is not None:
        reset.checkpoint_me()
    emit({"event": "ready", "pid": os.getpid(), "retained": list(retained)})
    while True:
        line = sys.stdin.buffer.readline(65537)
        if not line or len(line) > 65536 or not line.endswith(b"\n"):
            return 17
        request = json.loads(line)
        if request["operation"] == "reset":
            if reset is not None:
                reset.restore_me()
                raise RuntimeError("Groundhog returned without restoring the checkpoint")
            return 0
        if request["operation"] == "stop":
            return 17
        if request["operation"] != "task":
            raise ValueError("unknown fixture operation")
        work = request["work"]
        if type(work) is not int or not 1 <= work <= 100:
            raise ValueError("work outside fixture bounds")
        retained[request["source"]] = request["marker"]
        started = time.process_time_ns()
        materialization_cpu_ms = materialization_wall_ms = 0.0
        source_materialized = False
        if REPORT_MODULE is None:
            value = calculate(work)
        else:
            source = request["source"]
            if source not in fixtures:
                materialization_cpu_start = time.process_time_ns()
                materialization_wall_start = time.perf_counter_ns()
                fixtures[source] = REPORT_MODULE.make_fixture(source, REPORT_STATE_KIB)
                materialization_wall_ms = (time.perf_counter_ns()-materialization_wall_start)/1e6
                materialization_cpu_ms = (time.process_time_ns()-materialization_cpu_start)/1e6
                source_materialized = True
            value = REPORT_MODULE.compute_report(fixtures[source], work)
        cpu_ms = (time.process_time_ns() - started) / 1e6
        emit({"event": "result", "task_id": request["task_id"],
              "payload": {"task_id": request["task_id"], "source": request["source"],
                          "marker": retained[request["source"]], "value": value},
              "retained": sorted(retained), "cpu_ms": cpu_ms,
              "source_materialized": source_materialized,
              "materialization_cpu_ms": materialization_cpu_ms,
              "materialization_wall_ms": materialization_wall_ms,
              "retained_payload_bytes": sum(fixture.byte_count for fixture in fixtures.values()),
              "worker_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})


def main():
    global REPORT_MODULE, REPORT_STATE_KIB
    faulthandler.enable()
    mode = sys.argv[1]
    if "--report-state-kib" in sys.argv:
        # -I intentionally excludes the package's directory from imports.
        # Load only this pinned, adjacent fixture implementation before forking
        # or checkpointing. No source payload is created in the clean template.
        import importlib.util
        from pathlib import Path
        index = sys.argv.index("--report-state-kib")
        if index != len(sys.argv)-2:
            raise ValueError("invalid report fixture arguments")
        REPORT_STATE_KIB = int(sys.argv[index+1])
        if not 0 <= REPORT_STATE_KIB <= 8192:
            raise ValueError("report fixture outside 0..8192 KiB")
        spec = importlib.util.spec_from_file_location(
            "cohortguard_report_fixture", Path(__file__).with_name("report_fixture.py"))
        REPORT_MODULE = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = REPORT_MODULE
        spec.loader.exec_module(REPORT_MODULE)
    # Initialize imports/formatting using public values before any checkpoint.
    json.dumps({"public": True})
    calculate(1)
    if mode == "groundhog":
        loader = os.environ.get("COHORTGUARD_SHIM_LOADER", "CDLL")
        if loader not in {"CDLL", "PyDLL"}:
            raise ValueError("unsupported Groundhog shim loader")
        # Diagnostic only: compare a released-GIL FFI boundary with one that
        # retains the GIL across checkpoint/restore. Upstream stays unchanged.
        library = getattr(ctypes, loader)(sys.argv[2])
        loop(library)
    elif mode == "fork":
        while True:
            child = os.fork()
            if child == 0:
                os._exit(loop(None))
            _, status = os.waitpid(child, 0)
            if os.waitstatus_to_exitcode(status) != 0:
                return
    elif mode == "exec":
        loop(None)
    else:
        raise ValueError("unknown reset implementation")


if __name__ == "__main__":
    main()
