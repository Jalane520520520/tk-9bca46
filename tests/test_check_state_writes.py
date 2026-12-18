import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_state_writes.py"


def run(source: str, *flags: str) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "x.py"
        path.write_text(source, encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), *flags, str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    return r.returncode, r.stdout


class StateWritesTest(unittest.TestCase):
    def test_open_for_write_is_reported(self):
        rc, out = run('open(p, "w").write("x")\n')
        self.assertEqual(rc, 1)
        self.assertIn("state-file-written-in-place", out)

    def test_open_for_binary_write_with_more_arguments_is_reported(self):
        rc, _ = run('open(p, "wb", buffering=0)\n')
        self.assertEqual(rc, 1)

    def test_write_text_and_write_bytes_are_reported(self):
        self.assertEqual(run("p.write_text('x')\n")[0], 1)
        self.assertEqual(run("p.write_bytes(b'x')\n")[0], 1)

    def test_reading_and_appending_are_not_reported(self):
        self.assertEqual(run('open(p, "r")\nopen(p)\nopen(p, "a")\n')[0], 0)

    def test_a_write_to_the_temp_file_is_not_reported(self):
        self.assertEqual(
            run("tmp.write_text('x')\ntmp.write_bytes(b'x')\n")[0], 0
        )

    def test_the_nosemgrep_comment_silences_it_on_the_line_or_above(self):
        above = "# nosemgrep: state-file-written-in-place\np.write_text('x')\n"
        same = "p.write_text('x')  # nosemgrep: state-file-written-in-place\n"
        self.assertEqual(run(above)[0], 0)
        self.assertEqual(run(same)[0], 0)

    def test_a_nosemgrep_for_another_rule_does_not_silence_it(self):
        self.assertEqual(
            run("# nosemgrep: other-rule\np.write_text('x')\n")[0], 1
        )

    def test_disable_nosem_reports_the_silenced_call(self):
        src = "# nosemgrep: state-file-written-in-place\np.write_text('x')\n"
        self.assertEqual(run(src, "--disable-nosem")[0], 1)

    def test_the_real_package_has_no_findings(self):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), str(ROOT / "spm_report")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r.returncode, 0, r.stdout)

    @unittest.skipUnless(shutil.which("semgrep"), "semgrep is not installed")
    def test_it_finds_exactly_what_semgrep_finds(self):
        package = ROOT / "spm_report"
        mine = subprocess.run(
            [sys.executable, str(SCRIPT), "--disable-nosem", str(package)],
            capture_output=True,
            text=True,
            check=False,
        )
        ours = sorted(
            ":".join(line.split(":")[:2]) for line in mine.stdout.splitlines()
        )
        sem = subprocess.run(
            [
                "semgrep",
                "--config",
                str(ROOT / "semgrep-rules.yml"),
                "--metrics=off",
                "--disable-version-check",
                "--quiet",
                "--disable-nosem",
                "--json",
                str(package),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        theirs = sorted(
            f"{r['path']}:{r['start']['line']}"
            for r in json.loads(sem.stdout)["results"]
        )
        self.assertEqual(ours, theirs)
