"""Resolve the single Compose file with example settings, without a daemon or credentials."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1]


class ComposeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "coinjoin-lab-deploy"
        self.project.mkdir()
        shutil.copyfile(DEPLOY / "compose.yaml", self.project / "compose.yaml")
        self.example = (DEPLOY / ".env.example").read_text()

    def config(self, profile=None, **options):
        contents = self.example
        if profile is not None:
            contents = contents.replace("COMPOSE_PROFILES=prod", f"COMPOSE_PROFILES={profile}")
        (self.project / ".env").write_text(
            contents + "\n" + "".join(f"{k}={v}\n" for k, v in options.items())
        )
        result = subprocess.run(
            ["docker", "compose", "config", "--format", "json"],
            cwd=self.project,
            env={"HOME": str(self.root), "PATH": os.environ["PATH"]},
            check=True,
            text=True,
            capture_output=True,
        )
        return json.loads(result.stdout)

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
