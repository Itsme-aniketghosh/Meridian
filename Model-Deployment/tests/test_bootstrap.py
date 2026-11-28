"""bootstrap.sh (S8) --dry-run: with gcloud, terraform, docker and curl stubbed, it prints the commands a fresh project
gets, every name from deploy.toml (D4), and touches nothing but the stubs' version checks.

    python -m unittest Model-Deployment/tests/test_bootstrap.py -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1]
REPO = DEPLOY.parent
sys.path.insert(0, str(DEPLOY))
import deploy_config  # noqa: E402

PROJECT = "fake-proj-123"


def find_bash():
    """PATH's bash; on Windows not System32's (WSL, which can't run this checkout's Python), but Git's."""
    bash = shutil.which("bash")
    if os.name != "nt" or (bash and "system32" not in bash.lower()):
        return bash
    git = shutil.which("git")
    for up in Path(git).resolve().parents if git else []:
        if (up / "bin" / "bash.exe").exists():
            return str(up / "bin" / "bash.exe")
    return None


BASH = find_bash()
STUB = '#!/bin/sh\necho "{name} $*" >> "{log}"\n{out}\n'
VERSIONS = {"gcloud": 'echo "Google Cloud SDK 540.0.0"', "terraform": 'echo "Terraform v1.16.4"',
            "docker": 'echo "29.1.0"', "curl": ""}


@unittest.skipUnless(BASH, "no bash here (Windows without Git Bash)")
class DryRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.log = cls.tmp / "calls.log"
        cls.log.write_text("")
        for name, out in VERSIONS.items():
            (cls.tmp / name).write_text(STUB.format(name=name, log=cls.log.as_posix(), out=out), newline="\n")
        (cls.tmp / "python3").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', newline="\n")
        for f in cls.tmp.iterdir():
            f.chmod(0o755)
        cls.env = {**os.environ, "PATH": str(cls.tmp) + os.pathsep + os.environ["PATH"]}
        for var in ("PROJECT_ID", "MERIDIAN_SLACK_WEBHOOK", "MERIDIAN_DEPLOY_PROJECT", "ALERT_EMAILS", "REDEPLOY",
                    "SLACK_CHANNEL"):
            cls.env.pop(var, None)
        cls.result = cls.bootstrap(PROJECT, "--dry-run")
        cls.out = cls.result.stdout
        cls.calls = cls.log.read_text().splitlines()   # before the other runs add theirs
        cls.cfg = deploy_config.load(project=PROJECT, use_env=False)
        cls.champion = json.loads((REPO / "Model-Pipeline" / "registry" / "champion.json").read_text())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def bootstrap(cls, *args):
        return subprocess.run([BASH, (DEPLOY / "bootstrap.sh").as_posix(), *args], env=cls.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)

    def test_it_finishes(self):
        self.assertEqual(self.result.returncode, 0, self.result.stderr)

    def test_the_commands_use_deploy_tomls_names(self):
        service, region = self.cfg["services"]["risk"]["name"], self.cfg["gcp"]["region"]
        version = self.champion["version"]
        image = f"{self.cfg['derived']['images']['risk']}:{version}"
        where = f"--region {region} --project {PROJECT}"
        for line in [
            f"+ gcloud storage buckets create gs://{self.cfg['buckets']['tfstate']} --project {PROJECT} "
            f"--location {region}",
            f"init -input=false -reconfigure -backend-config=bucket={self.cfg['buckets']['tfstate']}",
            f"apply -input=false -auto-approve -var project_id={PROJECT} -var-file=bootstrap-{PROJECT}.tfvars.json",
            f"--build-arg MODEL_VERSION={version} --build-arg MODEL_MD5={self.champion['model_md5']} -t {image}",
            f"+ docker push {image}",
            f"+ gcloud run deploy {service} {where} --image",
            f"--no-traffic --tag c-{version[:12]} --quiet",
            f"+ gcloud run services update-traffic {service} {where} --to-revisions",
            f"+ gcloud storage cp gs://{self.cfg['buckets']['cache']}/{self.cfg['serve_history']['object']}",
            self.cfg["smoke"]["sha"],
        ]:
            self.assertIn(line, self.out)
        self.assertTrue(image.startswith(f"{region}-docker.pkg.dev/{PROJECT}/{self.cfg['registry']['images']}/"))

    def test_nothing_runs_but_version_checks(self):
        want = ["terraform version", "gcloud --version", "docker version --format {{.Server.Version}}"]
        self.assertEqual(sorted(self.calls), sorted(want))

    def test_the_team_project_is_refused(self):
        r = self.bootstrap(self.cfg["gcp"]["team_project"], "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("team's own project", r.stderr)

    def test_destroy_never_builds(self):
        r = self.bootstrap(PROJECT, "--dry-run", "--destroy")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"destroy -var project_id={PROJECT}", r.stdout)
        self.assertNotIn("docker", r.stdout)


if __name__ == "__main__":
    unittest.main()
