"""Run inside an isolated frontend image with only the Lab's example requests."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from server import Handler
from coinjoin_pipeline.run_layout import run_layout


def request(payload):
    # Use the same python3 -c invocation and reply decoder as the socket server.
    reply = Handler.operation(None, {"program": lab["program"], "payload": payload})
    if reply["code"]:
        raise SystemExit(reply["stderr"])
    return json.loads(reply["stdout"])


lab = json.load(sys.stdin)
if lab["layout"] != run_layout():
    raise SystemExit("Lab shared/run-layout.json differs from the pipeline in cj-frontend")
if request({"operation": "jobs", "runIds": []}) != {"runs": {}, "warnings": []}:
    raise SystemExit("Unexpected response from cj-frontend for an empty run list")

plans = {}
for launch in lab["launches"]:
    run_id = launch["runId"]
    with tempfile.TemporaryDirectory() as work:
        scenario = Path(work, "scenarios", "lab", run_id + ".json")
        scenario.parent.mkdir(parents=True)
        scenario.write_text(json.dumps(launch["scenario"]))
        Path(work, "experiment.yaml").write_text(launch["yaml"])
        # The dry run renders full job scripts and may warn about offline registry lookups.
        check = subprocess.run(
            ["cjp", "run", "experiment.yaml", "--dry-run"],
            cwd=work,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
        if check.returncode:
            raise SystemExit(f"{run_id} dry run failed: {check.stderr}")
    if lab["preview"]:
        plans[run_id] = request(
            {
                "operation": "plan",
                "launcher": launch["launcher"],
                "namespace": launch["namespace"],
                "yaml": launch["yaml"],
            }
        )
print(json.dumps({"plans": plans, "revision": os.environ["COINJOIN_PIPELINE_GIT_COMMIT"]}))
