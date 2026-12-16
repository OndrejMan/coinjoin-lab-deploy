"""Resolve the single Compose file with example settings, without a daemon or credentials."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .pair_changed import image_tags
else:
    from pair_changed import image_tags

DEPLOY = Path(__file__).resolve().parents[1]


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
        shutil.copyfile(DEPLOY / "compose.yaml", self.project / "compose.yaml")
        self.example = (DEPLOY / ".env.example").read_text()

    def config(self, profile=None, *, pinned=False, **options):
        contents = self.example
        if profile is not None:
            contents = contents.replace("COMPOSE_PROFILES=prod", f"COMPOSE_PROFILES={profile}")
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
        for mode in ("dev", "prod"):
            for options, address in (
                ({}, "127.0.0.1"),
                ({"LAB_BIND": "0.0.0.0"}, "127.0.0.1"),
                ({"DANGEROUS_LAB_BIND": ""}, "127.0.0.1"),
                ({"DANGEROUS_LAB_BIND": "192.168.1.10"}, "192.168.1.10"),
            ):
                with self.subTest(mode=mode, options=options):
                    lab = self.config(mode, LAB_PORT=5180, **options)["services"]["lab"]
                    port, = lab["ports"]
                    self.assertEqual(port["host_ip"], address)
                    self.assertEqual(port["published"], "5180")
                    self.assertEqual(port["target"], 5173)

    def test_pbs_ssh_writes_need_a_separate_opt_in_and_are_frontend_only(self):
        for mode in ("dev", "prod"):
            key = "CJ_QSTAT_SSH_HOST"
            self.assertEqual(self.config(mode)["services"]["frontend"]["environment"][key], "")
            services = self.config(mode, CJ_QSTAT_SSH_HOST="login.example.org")["services"]
            self.assertEqual(services["frontend"]["environment"][key], "login.example.org")
            self.assertNotIn(key, services["lab"]["environment"])
            self.assertEqual(services["frontend"]["environment"]["CJ_PBS_SSH_WRITES"], "0")
            services = self.config(mode, CJ_QSTAT_SSH_HOST="login.example.org", CJ_PBS_SSH_WRITES="1")["services"]
            self.assertEqual(services["frontend"]["environment"]["CJ_PBS_SSH_WRITES"], "1")
            self.assertNotIn("CJ_PBS_SSH_WRITES", services["lab"]["environment"])

    def test_pinned_pair_overrides_both_floating_tags(self):
        pins = versions()
        services = self.config(pinned=True)["services"]
        self.assertEqual(set(services), {"lab", "frontend"})
        self.assertEqual(services["lab"]["image"], "ghcr.io/ondrejman/scenario-lab:" + pins["LAB_TAG"])
        self.assertEqual(
            services["frontend"]["image"], "ghcr.io/ondrejman/cj-frontend:" + pins["FRONTEND_TAG"]
        )

    @staticmethod
    def mounts(service):
        return {v["target"]: v for v in service["volumes"]}

    def test_published_images_need_no_sibling_checkout(self):
        model = self.config()
        self.assertEqual(model["name"], "coinjoin-lab")
        services = model["services"]
        self.assertEqual(set(services), {"lab", "frontend"})
        self.assertNotIn("secrets", model)
        for service in services.values():
            self.assertNotIn("build", service)
            self.assertEqual(service["pull_policy"], "always")
            self.assertTrue(service["image"].startswith("ghcr.io/ondrejman/"))
        self.assertEqual(self.mounts(services["lab"])["/workspace/lab-runs"]["source"], "lab-runs")
        self.assertEqual(self.mounts(services["frontend"])["/run/cj-frontend"]["source"], "frontend-socket")

    def test_catalogue_mount_is_outside_the_lab_checkout(self):
        target = "/workspace/coinjoin-scenarios"
        default = self.mounts(self.config()["services"]["lab"])[target]
        self.assertEqual((default["type"], default["source"]), ("volume", "scenarios"))
        for mode in ("prod", "dev"):
            with self.subTest(mode=mode):
                lab = self.config(mode, LAB_SCENARIOS_DIR="../catalogue")["services"]["lab"]
                mounts = self.mounts(lab)
                self.assertNotIn("/workspace/scenario-lab/scenarios", mounts)
                self.assertEqual(Path(mounts[target]["source"]), self.root / "catalogue")

    def test_only_frontend_mounts_the_optional_kerberos_directory(self):
        for mode in ("prod", "dev"):
            with self.subTest(mode=mode):
                services = self.config(mode)["services"]
                path = self.project / ".secrets/kerberos"
                mount = self.mounts(services["frontend"])["/run/secrets/kerberos"]
                self.assertEqual(Path(mount["source"]), path)
                self.assertTrue(mount["read_only"])
                for volume in services["lab"]["volumes"]:
                    self.assertNotIn(Path(volume.get("source", "")), [path, *path.parents])
                custom = self.config(mode, CJ_KERBEROS_DIR="./private/krb")
                mounts = self.mounts(custom["services"]["frontend"])
                self.assertEqual(
                    Path(mounts["/run/secrets/kerberos"]["source"]), self.project / "private/krb"
                )

    def test_dev_preserves_the_old_project_and_live_sources(self):
        model = self.config("dev", COMPOSE_PROJECT_NAME="scenario-lab")
        services = model["services"]
        self.assertEqual(set(services), {"lab", "frontend", "pipeline-runtime"})
        self.assertNotIn("secrets", model)
        self.assertEqual(model["volumes"]["frontend-ticket"]["name"], "scenario-lab_frontend-ticket")
        lab, frontend = services["lab"], services["frontend"]
        self.assertEqual(lab["build"]["target"], "dev")
        self.assertEqual(frontend["container_name"], "cj-frontend")
        self.assertEqual(frontend["build"]["additional_contexts"]["pipeline"], "service:pipeline-runtime")
        self.assertEqual(services["pipeline-runtime"]["scale"], 0)
        for key, directory in (
            ("lab", "scenario-lab"),
            ("frontend", "cj-frontend"),
            ("pipeline-runtime", "coinjoin-pipeline"),
        ):
            self.assertEqual(Path(services[key]["build"]["context"]), self.root / directory)
            self.assertTrue(services[key]["image"].endswith(":local"))
        lab_mounts, frontend_mounts = self.mounts(lab), self.mounts(frontend)
        for name in ("scenario-lab", "lab-runs", "metacentrum-data", "coinjoin-scenarios"):
            self.assertEqual(Path(lab_mounts["/workspace/" + name]["source"]), self.root / name)
        self.assertTrue(lab_mounts["/workspace/coinjoin-scenarios"]["read_only"])
        self.assertEqual(
            Path(frontend_mounts["/workspace/coinjoin-pipeline"]["source"]), self.root / "coinjoin-pipeline"
        )
        self.assertEqual(
            Path(frontend_mounts["/run/cj-frontend"]["source"]),
            self.root / "scenario-lab/.frontend-container",
        )
        self.assertEqual(lab["environment"]["LAB_SITE_CONFIG"], frontend["environment"]["CJ_SITE_CONFIG"])

    def test_invalid_or_combined_modes_fail(self):
        for profile in ("dev,prod", "typo", "dev-auto", "prod-auto"):
            with self.subTest(profile=profile), self.assertRaises(subprocess.CalledProcessError):
                self.config(profile)


if __name__ == "__main__":
    unittest.main()
