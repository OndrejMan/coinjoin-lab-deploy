"""Decide whether the deployment workflow needs to pull the two published images."""

import subprocess
import sys
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1]


def image_tags(text):
    # test_compose.py validates the complete file before this step runs.
    return sorted(line for line in text.splitlines() if line.startswith(("LAB_TAG=", "FRONTEND_TAG=")))


def pair_changed(base, repo=DEPLOY):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True)

    # A new branch or the first addition of versions.env introduces both images.
    if base == "0" * 40 or not git("ls-tree", "--name-only", base, "--", "versions.env"):
        return True
    previous = git("show", f"{base}:versions.env")
    current = (repo / "versions.env").read_text()
    return image_tags(previous) != image_tags(current)


if __name__ == "__main__":
    print("changed=" + str(pair_changed(sys.argv[1])).lower())
