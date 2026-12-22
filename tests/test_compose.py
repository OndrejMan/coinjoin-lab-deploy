"""Resolve the Compose project with example settings, without a daemon or credentials."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from itertools import product
from pathlib import Path

if __package__:
    from .pair_changed import image_tags
else:
    from pair_changed import image_tags

DEPLOY = Path(__file__).resolve().parents[1]
SOURCES = ("LAB_SOURCE", "FRONTEND_SOURCE", "PIPELINE_SOURCE", "EXPLORER_SOURCE")


def versions():
    """Only allow full commit tags and immutable digests from the tracked file."""
    values = {}
    for line in (DEPLOY / "versions.env").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        if key in values or key not in {"LAB_TAG", "FRONTEND_TAG", "PIPELINE_REVISION"}:
            raise ValueError(f"Unexpected or repeated version key: {key}")
        pattern = r"[0-9a-f]{40}" if key == "PIPELINE_REVISION" else r"[0-9a-f]{40}@sha256:[0-9a-f]{64}"
        if not re.fullmatch(pattern, value):
            raise ValueError(f"Invalid pin for {key}")
        values[key] = value
    if len(values) != 3:
        raise ValueError("Both images and the embedded pipeline revision are required")
    return values


class ImageTagTest(unittest.TestCase):
    pins = "LAB_TAG=lab@digest1\nFRONTEND_TAG=frontend@digest2\nPIPELINE_REVISION=old\n"

    def test_either_tag_or_digest_triggers_the_image_check(self):
        for value in ("lab", "frontend", "digest1", "digest2"):
            with self.subTest(value=value):
                changed = self.pins.replace(value, "new")
                self.assertNotEqual(image_tags(self.pins), image_tags(changed))

    def test_comments_order_and_pipeline_metadata_do_not_trigger_pulls(self):
        other = "\n".join(reversed(self.pins.splitlines())) + "\n# LAB_TAG=latest\n"
        other = other.replace("old", "new")
        self.assertEqual(image_tags(self.pins), image_tags(other))


class ComposeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "coinjoin-lab-deploy"
        self.project.mkdir()
        for name in ("compose.yaml", "sources.yaml"):
            shutil.copyfile(DEPLOY / name, self.project / name)
        shutil.copytree(DEPLOY / "compose", self.project / "compose")
        self.example = (DEPLOY / ".env.example").read_text()

    def config(self, *, pinned=False, omit_sources=False, **options):
        contents = self.example
        if omit_sources:
            contents = "\n".join(
                line for line in contents.splitlines() if line.partition("=")[0] not in SOURCES
            )
        (self.project / ".env").write_text(
            contents + "\n" + "".join(f"{k}={v}\n" for k, v in options.items())
        )
        args = ["docker", "compose"]
        if pinned:
            args.extend(["--env-file", ".env", "--env-file", str(DEPLOY / "versions.env")])
        result = subprocess.run(
            [*args, "config", "--format", "json"],
            cwd=self.project,
            env={"HOME": str(self.root), "PATH": os.environ["PATH"]},
            check=True,
            text=True,
            capture_output=True,
        )
        return json.loads(result.stdout)

    def test_network_access_requires_explicit_bind_address(self):
        for mode in ("image", "local"):
            for options, address in (
                ({}, "127.0.0.1"),
                ({"LAB_BIND": "0.0.0.0"}, "127.0.0.1"),
                ({"DANGEROUS_LAB_BIND": ""}, "127.0.0.1"),
                ({"DANGEROUS_LAB_BIND": "192.168.1.10"}, "192.168.1.10"),
            ):
                with self.subTest(mode=mode, options=options):
                    model = self.config(**dict.fromkeys(SOURCES, mode), LAB_PORT=5180, **options)
                    port, = model["services"]["lab"]["ports"]
                    self.assertEqual(port["host_ip"], address)
                    self.assertEqual(port["published"], "5180")
                    self.assertEqual(port["target"], 5173)

    def test_pinned_pair_overrides_both_floating_tags(self):
        pins = versions()
        services = self.config(pinned=True)["services"]
        self.assertEqual(set(services), {"lab", "frontend"})
        self.assertEqual(services["lab"]["image"], "ghcr.io/ondrejman/scenario-lab:" + pins["LAB_TAG"])
        self.assertEqual(
            services["frontend"]["image"], "ghcr.io/ondrejman/cj-frontend:" + pins["FRONTEND_TAG"]
        )

        env = services["frontend"]["environment"]
        self.assertEqual(env["COINJOIN_FRONTEND_IMAGE"], services["frontend"]["image"])
        self.assertEqual(env["COINJOIN_LAB_IMAGE"], services["lab"]["image"])
        self.assertEqual(env["COINJOIN_LAB_SOURCE"], "image")

    @staticmethod
    def mounts(service):
        return {v["target"]: v for v in service["volumes"]}

    def test_published_images_need_no_sibling_checkout(self):
        model = self.config()
        self.assertEqual(self.config(omit_sources=True), model)
        self.assertEqual(model["name"], "coinjoin-lab")
        services = model["services"]
        self.assertEqual(set(services), {"lab", "frontend"})
        self.assertNotIn("secrets", model)
        for service in services.values():
            self.assertNotIn("profiles", service)
            self.assertNotIn("build", service)
            self.assertEqual(service["pull_policy"], "always")
            self.assertTrue(service["image"].startswith("ghcr.io/ondrejman/"))
            site = self.mounts(service)["/workspace/site"]
            self.assertEqual(Path(site["source"]), self.project / "site")
            self.assertTrue(site["read_only"])
        self.assertEqual(self.mounts(services["lab"])["/workspace/lab-runs"]["source"], "lab-runs")
        self.assertEqual(
            self.mounts(services["lab"])["/workspace/scenario-lab/.frontend-container"]["source"],
            "frontend-socket",
        )
        self.assertEqual(self.mounts(services["frontend"])["/run/cj-frontend"]["source"], "frontend-socket")

    def test_independent_sources_keep_data_and_socket(self):
        baseline = self.config()["services"]
        for choices in product(("image", "local"), repeat=4):
            options = dict(zip(SOURCES, choices))
            with self.subTest(**options):
                services = self.config(**options)["services"]
                build_lab = options["LAB_SOURCE"] == options["EXPLORER_SOURCE"] == "local"
                build_runtime = options["FRONTEND_SOURCE"] == options["PIPELINE_SOURCE"] == "local"
                expected = {"lab", "frontend"}
                if build_runtime:
                    expected.add("pipeline-runtime")
                    runtime = services["pipeline-runtime"]
                    self.assertEqual(runtime["scale"], 0)
                    self.assertEqual(Path(runtime["build"]["context"]), self.root / "coinjoin-pipeline")
                    self.assertEqual(runtime["build"]["dockerfile"], "container/runtime.Dockerfile")
                self.assertEqual(set(services), expected)
                lab, frontend = services["lab"], services["frontend"]
                if build_lab:
                    self.assertEqual(lab["pull_policy"], "build")
                    self.assertEqual(lab["image"], "scenario-lab:local")
                    self.assertEqual(Path(lab["build"]["context"]), self.root / "scenario-lab")
                    self.assertEqual(lab["build"]["target"], "deploy")
                    explorer = lab["build"]["additional_contexts"]["explorer"]
                    self.assertEqual(Path(explorer), self.root / "coinjoin-explorer")
                else:
                    self.assertEqual(lab["image"], baseline["lab"]["image"])
                    self.assertEqual(lab["pull_policy"], "always")
                    self.assertNotIn("build", lab)
                if options["FRONTEND_SOURCE"] == "local":
                    self.assertEqual(frontend["pull_policy"], "build")
                    self.assertEqual(frontend["image"], "cj-frontend:local")
                    self.assertEqual(Path(frontend["build"]["context"]), self.root / "cj-frontend")
                    contexts = {"pipeline": "service:pipeline-runtime"} if build_runtime else {}
                    self.assertEqual(frontend["build"].get("additional_contexts", {}), contexts)
                else:
                    self.assertEqual(frontend["image"], baseline["frontend"]["image"])
                    self.assertEqual(frontend["pull_policy"], "always")
                    self.assertNotIn("build", frontend)
                for name in baseline:
                    mounts = self.mounts(services[name])
                    for target, mount in self.mounts(baseline[name]).items():
                        self.assertEqual(mounts[target], mount)
                self.assertEqual(lab["environment"]["LAB_SITE_CONFIG"], "/workspace/site/site.json")
                self.assertEqual(frontend["environment"]["CJ_SITE_CONFIG"], "/workspace/site/site.json")
                for key, service, path in (
                    ("LAB_SOURCE", lab, "scenario-lab"),
                    ("PIPELINE_SOURCE", frontend, "coinjoin-pipeline"),
                    ("EXPLORER_SOURCE", lab, "coinjoin-explorer/coinjoin-analysis/src/cj_browser"),
                ):
                    mount = self.mounts(service).get("/workspace/" + path)
                    if options[key] == "image":
                        self.assertIsNone(mount)
                    else:
                        self.assertEqual(Path(mount["source"]), self.root / path)
                        self.assertFalse(mount["bind"].get("create_host_path", False))
                        if key == "EXPLORER_SOURCE":
                            self.assertTrue(mount["read_only"])
                modules = self.mounts(lab).get("/workspace/scenario-lab/node_modules")
                if options["LAB_SOURCE"] == "local":
                    self.assertEqual(modules["type"], "volume")
                else:
                    self.assertIsNone(modules)
                self.assertEqual(
                    frontend["environment"].get("COINJOIN_PIPELINE_GIT_COMMIT"),
                    "" if options["PIPELINE_SOURCE"] == "local" else None,
                )

    def test_only_local_lab_with_custom_checkout_and_pinned_images(self):
        services = self.config(
            pinned=True, omit_sources=True, LAB_SOURCE="local", LAB_CHECKOUT_DIR="../my-lab"
        )["services"]
        lab = services["lab"]
        self.assertEqual(Path(self.mounts(lab)["/workspace/scenario-lab"]["source"]), self.root / "my-lab")
        self.assertTrue(lab["image"].endswith(versions()["LAB_TAG"]))
        frontend = services["frontend"]
        self.assertEqual(frontend["environment"].pop("COINJOIN_LAB_SOURCE"), "local")
        published = self.config(pinned=True)["services"]["frontend"]
        published["environment"].pop("COINJOIN_LAB_SOURCE")
        self.assertEqual(frontend, published)

    def test_invalid_sources_fail(self):
        for key in SOURCES:
            with self.subTest(key=key), self.assertRaises(subprocess.CalledProcessError):
                self.config(**{key: "typo"})

    def test_catalogue_mount_is_outside_the_lab_checkout(self):
        target = "/workspace/coinjoin-scenarios"
        default = self.mounts(self.config()["services"]["lab"])[target]
        self.assertEqual((default["type"], default["source"]), ("volume", "scenarios"))
        for mode in ("image", "local"):
            with self.subTest(mode=mode):
                model = self.config(**dict.fromkeys(SOURCES, mode), LAB_SCENARIOS_DIR="../catalogue")
                mounts = self.mounts(model["services"]["lab"])
                self.assertNotIn("/workspace/scenario-lab/scenarios", mounts)
                self.assertEqual(Path(mounts[target]["source"]), self.root / "catalogue")

    def test_only_frontend_mounts_the_optional_kerberos_directory(self):
        for mode in ("image", "local"):
            with self.subTest(mode=mode):
                services = self.config(**dict.fromkeys(SOURCES, mode))["services"]
                path = self.project / ".secrets/kerberos"
                mount = self.mounts(services["frontend"])["/run/secrets/kerberos"]
                self.assertEqual(Path(mount["source"]), path)
                self.assertTrue(mount["read_only"])
                for volume in services["lab"]["volumes"]:
                    self.assertNotIn(Path(volume.get("source", "")), [path, *path.parents])
                custom = self.config(**dict.fromkeys(SOURCES, mode), CJ_KERBEROS_DIR="./private/krb")
                mounts = self.mounts(custom["services"]["frontend"])
                self.assertEqual(
                    Path(mounts["/run/secrets/kerberos"]["source"]), self.project / "private/krb"
                )

    def test_host_paths_are_independent_of_sources(self):
        for mode in ("image", "local"):
            with self.subTest(mode=mode):
                model = self.config(
                    **dict.fromkeys(SOURCES, mode),
                    COMPOSE_PROJECT_NAME="scenario-lab",
                    LAB_SITE_DIR="../scenario-lab/site",
                    LAB_SITE_FILE="custom.json",
                    LAB_RUNS_HOST_DIR="../lab-runs",
                    LAB_DOWNLOAD_HOST_DIR="../downloads",
                    LAB_SCENARIOS_DIR="../catalogue",
                    LAB_SCENARIOS_ACCESS="ro",
                    PIPELINE_RUNS_HOST_DIR="../coinjoin-pipeline/coinjoin-runs",
                    FRONTEND_SOCKET_DIR="../scenario-lab/.frontend-container",
                    KRB5_CONFIG_FILE="/etc/krb5.conf",
                    S3_QUOTA_BYTES="12345",
                )
                self.assertEqual(model["volumes"]["frontend-ticket"]["name"], "scenario-lab_frontend-ticket")
                lab, frontend = model["services"]["lab"], model["services"]["frontend"]
                self.assertEqual(lab["environment"]["LAB_SITE_CONFIG"], "/workspace/site/custom.json")
                self.assertEqual(frontend["environment"]["CJ_SITE_CONFIG"], "/workspace/site/custom.json")
                self.assertEqual(lab["environment"]["S3_QUOTA_BYTES"], "12345")
                self.assertEqual(lab["environment"]["LAB_DOWNLOAD_LABEL"], "../downloads")
                for service, target, source in (
                    (lab, "/workspace/site", "scenario-lab/site"),
                    (frontend, "/workspace/site", "scenario-lab/site"),
                    (lab, "/workspace/scenario-lab/.frontend-container", "scenario-lab/.frontend-container"),
                    (frontend, "/run/cj-frontend", "scenario-lab/.frontend-container"),
                    (lab, "/workspace/lab-runs", "lab-runs"),
                    (lab, "/workspace/metacentrum-data", "downloads"),
                    (lab, "/workspace/coinjoin-scenarios", "catalogue"),
                    (frontend, "/workspace/coinjoin-pipeline/coinjoin-runs", "coinjoin-pipeline/coinjoin-runs"),
                    (frontend, "/etc/krb5.conf", "/etc/krb5.conf"),
                ):
                    self.assertEqual(Path(self.mounts(service)[target]["source"]), self.root / source)
                self.assertTrue(self.mounts(lab)["/workspace/coinjoin-scenarios"]["read_only"])

    def test_custom_build_paths(self):
        services = self.config(
            **dict.fromkeys(SOURCES, "local"),
            CJ_FRONTEND_CHECKOUT_DIR="../fe",
            PIPELINE_CHECKOUT_DIR="../pipeline",
            EXPLORER_CHECKOUT_DIR="../explorer",
        )["services"]
        self.assertEqual(Path(services["frontend"]["build"]["context"]), self.root / "fe")
        self.assertEqual(Path(services["pipeline-runtime"]["build"]["context"]), self.root / "pipeline")
        explorer = services["lab"]["build"]["additional_contexts"]["explorer"]
        self.assertEqual(Path(explorer), self.root / "explorer")
        target = "/workspace/coinjoin-explorer/coinjoin-analysis/src/cj_browser"
        self.assertEqual(
            Path(self.mounts(services["lab"])[target]["source"]),
            self.root / "explorer/coinjoin-analysis/src/cj_browser",
        )


if __name__ == "__main__":
    unittest.main()
