"""The two rules in semgrep-mechanical.yml about how a test is built: a test class that
inherits another class's tests, and a test that starts the web server itself.

Each reported case is the shape a reviewer caught by hand (PR 134 ran two tests twice,
PR 132 rebuilt LiveApp); each clean case is the accepted way, copied from the project.
Run: python3 -m unittest discover -s tools/precommit/tests -p "test_mechanical_test_shape.py"
"""

import unittest

from support import PROJECT, semgrep_on

RULES = PROJECT / "semgrep-mechanical.yml"
INHERITS_RULE = "test-class-inherits-tests"
SERVER_RULE = "test-starts-its-own-server"


def reported(source, name):
    """Which of the two rules Semgrep reports on `source` saved as `name`."""
    _, output = semgrep_on(source, name, RULES)
    return {rule for rule in (INHERITS_RULE, SERVER_RULE) if rule in output}


class InheritedTests(unittest.TestCase):
    def test_a_class_inheriting_a_class_with_tests_is_reported(self):
        source = (
            "import unittest\n\n\n"
            "class CertificatePage(unittest.TestCase):\n"
            "    def setUp(self):\n"
            "        self.page = 1\n\n"
            "    def test_expired_certificate(self):\n"
            "        assert self.page\n\n\n"
            "class PressedTwice(CertificatePage):\n"
            "    def test_arrow_twice(self):\n"
            "        assert self.page\n"
        )
        self.assertEqual(
            reported(source, "tests/test_reset_cert_page.py"), {INHERITS_RULE}
        )

    def test_a_class_inheriting_a_setup_class_with_no_tests_is_clean(self):
        source = (
            "import unittest\n\n\n"
            "class CertificateForm(unittest.TestCase):\n"
            "    def setUp(self):\n"
            "        self.page = 1\n\n\n"
            "class PressedTwice(CertificateForm):\n"
            "    def test_arrow_twice(self):\n"
            "        assert self.page\n"
        )
        self.assertEqual(
            reported(source, "tests/test_reset_cert_page.py"), set()
        )


class OwnServer(unittest.TestCase):
    def test_a_test_calling_web_serve_is_reported(self):
        source = (
            "from spm_report import web\n\n\n"
            "def test_login():\n"
            '    web.serve("mock", port=0, open_browser=False)\n'
        )
        self.assertEqual(
            reported(source, "tests/test_web_login_pages.py"), {SERVER_RULE}
        )

    def test_live_app_itself_may_start_the_server(self):
        source = (
            "from spm_report import web\n\n\n"
            "class LiveApp:\n"
            "    def start(self):\n"
            '        web.serve("mock", port=0, open_browser=False)\n'
        )
        self.assertEqual(reported(source, "tests/live_app.py"), set())

    def test_app_code_outside_tests_is_not_checked(self):
        source = (
            "from spm_report import web\n\n\n"
            "def main():\n"
            '    web.serve("mock", port=0, open_browser=True)\n'
        )
        self.assertEqual(reported(source, "spm_report/launcher.py"), set())


if __name__ == "__main__":
    unittest.main()
