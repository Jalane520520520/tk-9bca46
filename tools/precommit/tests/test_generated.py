import re
import unittest

from support import LIMIT_BYTES, PRECOMMIT, PROJ_REL, HookCase, exact

MAX_EXEMPT_FILES = 4


def declared_generated():
    source = (PRECOMMIT / "check_size.py").read_text(encoding="utf-8")
    block = re.search(r"GENERATED = \{(.*?)\n\}", source, re.S).group(1)
    return re.findall(r'^\s+"([^"]+)": "([^"]*)",', block, re.M)


class ExemptList(unittest.TestCase):
    def test_list_is_tiny_and_every_entry_has_a_reason(self):
        entries = declared_generated()
        self.assertTrue(entries)
        self.assertLessEqual(len(entries), MAX_EXEMPT_FILES)
        for path, reason in entries:
            self.assertGreater(len(reason.strip()), 10, path)

    def test_only_the_requirements_files_and_matts_workflow_are_named(self):
        paths = sorted(p for p, _ in declared_generated())
        self.assertEqual(
            paths,
            [
                ".github/workflows/agent-implement-spec.yml",
                "ci/app/requirements.txt",
                "requirements.txt",
            ],
        )

    def test_no_folder_or_pattern_is_exempt(self):
        for path, _ in declared_generated():
            self.assertNotIn("*", path)
            self.assertFalse(path.endswith("/"), path)


class ExemptBehaviour(HookCase):
    def test_generated_requirements_files_pass_when_big(self):
        big = exact(LIMIT_BYTES * 2, "# ")
        self.repo.write("requirements.txt", big)
        self.repo.write("ci/app/requirements.txt", big)
        self.repo.add("requirements.txt", "ci/app/requirements.txt")
        self.assertPasses(*self.repo.commit())

    def test_matts_implement_spec_workflow_passes_when_big(self):
        path = ".github/workflows/agent-implement-spec.yml"
        self.repo.write(path, exact(LIMIT_BYTES * 2, "# "))
        self.repo.add(path)
        self.assertPasses(*self.repo.commit())

    def test_another_workflow_is_measured(self):
        path = ".github/workflows/agent-other.yml"
        self.repo.write(path, exact(LIMIT_BYTES + 1, "# "))
        self.repo.add(path)
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/{path}")

    def test_same_name_in_another_folder_is_measured(self):
        self.repo.write("tools/requirements.txt", exact(LIMIT_BYTES + 1))
        self.repo.add("tools/requirements.txt")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/tools/requirements.txt")

    def test_our_own_docs_and_data_are_measured(self):
        names = ("PLAN_v1.10.md", "chat.md", "需求.json", "需求清单.md")
        for name in names:
            self.repo.write(name, exact(LIMIT_BYTES + 1, "# "))
            self.repo.add(name)
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, *(f"{PROJ_REL}/{n}" for n in names))

    def test_evidence_and_notes_folders_are_measured(self):
        for name in ("evidence/run.log", "notes/db.md", "files/data.csv"):
            self.repo.write(name, exact(LIMIT_BYTES + 1))
            self.repo.add(name)
        rc, out = self.repo.commit()
        self.assertBlocked(
            rc,
            out,
            f"{PROJ_REL}/evidence/run.log",
            f"{PROJ_REL}/notes/db.md",
            f"{PROJ_REL}/files/data.csv",
        )


if __name__ == "__main__":
    unittest.main()
