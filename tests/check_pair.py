"""Verify the two published images in versions.env without starting either service."""

import json
import subprocess

from test_compose import DEPLOY, versions

TESTS = DEPLOY / "tests"


def image(name, pin, label):
    revision, digest = pin.split("@")
    ref = f"ghcr.io/ondrejman/{name}@{digest}"
    subprocess.run(["docker", "pull", "--quiet", ref], timeout=300, check=True)
    actual = subprocess.check_output(
        ["docker", "image", "inspect", "--format", '{{index .Config.Labels "' + label + '"}}', ref],
        text=True,
    ).strip()
    if revision != actual:
        raise SystemExit(f"{name} expected {revision}, image reports {actual}")
    return ref


def run(ref, command, source, payload, *options):
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network=none",
            "--user=1000:1000",
            "--env=HOME=/tmp",
            *options,
            "--entrypoint",
            command[0],
            ref,
            *command[1:],
            (TESTS / source).read_text(),
        ],
        input=json.dumps(payload),
        text=True,
        stdout=subprocess.PIPE,
        timeout=100,
    )
    if result.returncode:
        raise SystemExit(f"{source} failed in {ref} (exit {result.returncode})")
    return result.stdout


def main():
    pins = versions()
    lab = image("scenario-lab", pins["LAB_TAG"], "org.opencontainers.image.revision")
    frontend = image("cj-frontend", pins["FRONTEND_TAG"], "cz.ondrejman.cj-frontend.revision")

    def node(payload):
        return run(
            lab,
            ["node", "--input-type=module", "-e"],
            "pair_lab.mjs",
            payload,
            "--env=LAB_SITE_CONFIG=/tmp/site.json",
            f"--volume={DEPLOY}/site/site.example.json:/tmp/site.json:ro",
        )

    examples = json.loads(node({}))
    root = "/workspace/coinjoin-pipeline"
    result = json.loads(
        run(
            frontend,
            ["python3", "-B", "-c"],
            "pair_frontend.py",
            examples,
            f"--env=LAB_CHECKOUT={root}",
            f"--env=PYTHONPATH=/usr/local/lib/cj-frontend:{root}/src:{root}/pipeline",
        )
    )
    if result["revision"] != pins["PIPELINE_REVISION"]:
        raise SystemExit(f"Unexpected embedded pipeline revision: {result['revision']}")
    expected = {"compat-combined", "compat-reusable"}
    if {case["runId"] for case in examples["launches"]} != expected:
        raise SystemExit("The Lab must generate both workflow examples")
    if examples["preview"]:
        if set(result["plans"]) != expected:
            raise SystemExit("Missing or unexpected execution plans")
        node(result)
    print(
        f"Pair OK: run layout, frontend program, {len(examples['launches'])} dry runs, "
        f"{len(result['plans'])} previews. Pipeline {result['revision']}"
    )


if __name__ == "__main__":
    main()
