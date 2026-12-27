"""The two rules in semgrep-mechanical.yml about how a test is built: a test class that
inherits another class's tests, and a test that starts and runs the web server itself.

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

    def test_a_test_case_built_from_a_mixin_of_tests_is_clean(self):
        # tests/report_support.py WordPictureBox, "Part of WordDocument", in one file.
        source = (
            "import unittest\n\n\n"
            "class WordPictureBox:\n"
            '    """Part of WordDocument (see there for setUp and build)."""\n\n'
            "    def test_the_picture_box_says_where_the_picture_goes(self):\n"
            "        assert self.dir\n\n\n"
            "class WordDocument(WordPictureBox, unittest.TestCase):\n"
            "    def setUp(self):\n"
            "        self.dir = 1\n"
        )
        self.assertEqual(reported(source, "tests/test_report_word.py"), set())


class OwnServer(unittest.TestCase):
    def test_a_test_that_starts_and_runs_the_server_is_reported(self):
        # DbSelectSetup.setUp in tests/test_dbselect.py, the shape LiveApp replaces.
        source = (
            "import threading\nimport unittest\n\n"
            "from spm_report import web\n\n\n"
            "class DbSelectSetup(unittest.TestCase):\n"
            "    def setUp(self):\n"
            '        self.httpd = web.serve("mock", port=0, open_browser=False)\n'
            "        self.port = self.httpd.server_address[1]\n"
            "        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()\n"
            "        self.addCleanup(self.httpd.shutdown)\n"
        )
        self.assertEqual(
            reported(source, "tests/test_dbselect.py"), {SERVER_RULE}
        )

    def test_a_test_that_starts_the_unwrapped_server_is_reported(self):
        # DamagedStateFile.start in tests/test_state_files.py: serve.real skips the test wrapper.
        source = (
            "import threading\nimport unittest\n\n"
            "from spm_report import web\n\n\n"
            "class DamagedStateFile(unittest.TestCase):\n"
            "    def start(self):\n"
            '        self.httpd = web.serve.real("mock", port=0, open_browser=False)\n'
            "        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()\n"
        )
        self.assertEqual(
            reported(source, "tests/test_state_files.py"), {SERVER_RULE}
        )

    def test_a_test_of_serve_itself_that_never_runs_the_server_is_clean(self):
        # test_busy_port_falls_back in tests/test_dbselect.py: LiveApp cannot pick the port.
        source = (
            "import unittest\n\n"
            "from spm_report import web\n\n\n"
            "class DbSelectTest(unittest.TestCase):\n"
            "    def test_busy_port_falls_back(self):\n"
            "        taken = 8765\n"
            '        httpd = web.serve("mock", port=taken, open_browser=False)\n'
            "        self.addCleanup(httpd.server_close)\n"
            "        self.assertNotEqual(httpd.server_address[1], taken)\n"
        )
        self.assertEqual(reported(source, "tests/test_dbselect.py"), set())

    def test_live_app_itself_may_start_the_server(self):
        source = (
            "from spm_report import web\n\n\n"
            "class LiveApp:\n"
            "    def start(self):\n"
            '        self.httpd = web.serve("mock", port=0, open_browser=False)\n'
            "        self.httpd.serve_forever()\n"
        )
        self.assertEqual(reported(source, "tests/live_app.py"), set())

    def test_app_code_outside_tests_is_not_checked(self):
        source = (
            "from spm_report import web\n\n\n"
            "def main():\n"
            '    httpd = web.serve("mock", port=0, open_browser=True)\n'
            "    httpd.serve_forever()\n"
        )
        self.assertEqual(reported(source, "spm_report/launcher.py"), set())


if __name__ == "__main__":
    unittest.main()
