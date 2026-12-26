#!/bin/sh
python -B - <<'ENV'
import json,pathlib,platform,sys
fields=['cpu.max','memory.max','pids.max','memory.events','memory.current','memory.peak']
root=pathlib.Path('/sys/fs/cgroup')
values={name:(root/name).read_text().strip() if (root/name).exists() else None for name in fields}
pathlib.Path('/out/runtime-before.json').write_text(json.dumps({'platform':platform.platform(),'python':sys.version,'cgroup':values},indent=2)+'\n')
ENV
python -B -m cohortguard.heldout_bench --output /out/run-001 > /out/benchmark.log 2>&1
lab_exit_status=$?
python -B - <<'ENV'
import json,pathlib
root=pathlib.Path('/sys/fs/cgroup')
fields=['cpu.stat','memory.events','memory.current','memory.peak','pids.current']
pathlib.Path('/out/runtime-after.json').write_text(json.dumps({name:(root/name).read_text().strip() if (root/name).exists() else None for name in fields},indent=2)+'\n')
ENV
exit "$lab_exit_status"
