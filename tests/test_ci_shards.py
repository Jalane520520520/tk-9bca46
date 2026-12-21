"""CI splits the suite into parallel jobs by measured seconds (ticket 61); no test drops out.

The shard plugin (scripts/pytest_plugins/shard.py, `-p shard --shard=I/N`) keeps the test
files of job I and deselects the rest. Run here through pytest itself, on a folder of
small test files and a table of their seconds.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DEAL = Path(__file__).resolve().parents[1]

# One slow file and four quick ones: the slow one fills a job by itself. A class is
# timed on its own ("file::Class"), so two slow classes of one file can run side by side.
SECONDS = {
    "test_slow.py": 90,
    "test_a.py": 20,
    "test_b.py": 20,
    "test_classes.py::One": 60,
    "test_classes.py::Two": 60,
}
CLASSES = """
import unittest


class One(unittest.TestCase):
    def test_1(self):
        pass

    def test_2(self):
        pass


class Two(unittest.TestCase):
    def test_1(self):
        pass
"""
FILES = {
    "test_slow.py": 2,
    "test_a.py": 3,
    "test_b.py": 1,
    "test_c.py": 2,  # not in the table: a new file still runs somewhere
    "test_d.py": 1,
}


def run_shard(folder, shard):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(DEAL / "scripts" / "pytest_plugins")
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "shard",
            "-p",
            "no:cacheprovider",
            f"--shard={shard}",
            f"--shard-seconds={folder / 'seconds.json'}",
            "--collect-only",
            str(folder),
        ],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    tests = re.findall(r"^(test_\w+\.py::\S+)$", r.stdout, re.MULTILINE)
    return r.returncode, tests


class Shards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls._tmp.name)
        for name, count in FILES.items():
            body = "".join(
                f"def test_{i}():\n    pass\n\n" for i in range(count)
            )
            (cls.folder / name).write_text(body, encoding="utf-8")
        (cls.folder / "test_classes.py").write_text(CLASSES, encoding="utf-8")
        (cls.folder / "seconds.json").write_text(
            json.dumps(SECONDS), encoding="utf-8"
        )

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def files(self, tests):
        return {t.split("::")[0] for t in tests}

    def test_every_test_runs_in_exactly_one_of_the_jobs(self):
        seen = []
        for i in (1, 2, 3):
            code, tests = run_shard(self.folder, f"{i}/3")
            self.assertEqual(code, 0)
            seen += tests
        self.assertEqual(len(seen), sum(FILES.values()) + 3)
        self.assertEqual(len(set(seen)), len(seen))

    def test_the_slowest_file_has_a_job_to_itself(self):
        jobs = [
            self.files(run_shard(self.folder, f"{i}/3")[1]) for i in (1, 2, 3)
        ]
        self.assertIn({"test_slow.py"}, jobs)

    def test_the_classes_of_one_slow_file_go_to_different_jobs(self):
        jobs = [
            {t.rsplit("::", 1)[0] for t in run_shard(self.folder, f"{i}/3")[1]}
            for i in (1, 2, 3)
        ]
        holding = [
            j
            for j in jobs
            if j & {"test_classes.py::One", "test_classes.py::Two"}
        ]
        self.assertEqual(len(holding), 2)

    def test_a_job_number_outside_the_count_is_refused(self):
        code, _ = run_shard(self.folder, "4/3")
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
