import unittest

from support import (
    LIMIT_BYTES,
    HookCase,
    exact,
)


class AdviceTests(HookCase):
    def blocked(self, name, text):
        self.repo.write(name, text)
        self.repo.add(name)
        rc, out = self.repo.commit()
        self.assertNotEqual(rc, 0, out)
        return out

    def test_python_advice_lists_largest_top_level_items_with_lines(self):
        methods = "".join(
            f"    def m{i}(self):\n        return '{'z' * 300}'\n\n"
            for i in range(100)
        )
        text = (
            '"""doc"""\nimport os\n\n\nclass BigHandler:\n'
            + methods
            + "\n\ndef small():\n    return 1\n\n\n"
            + "".join(
                f"def render_{i}():\n    return '{'q' * 200}'\n\n\n"
                for i in range(5)
            )
            + "BIG_TEXT = '"
            + "w" * 3000
            + "'\n"
        )
        out = self.blocked("spm_report/web.py", text)
        self.assertIn("class BigHandler", out)
        self.assertRegex(out, r"BigHandler.*lines 5-\d+")
        self.assertIn("BIG_TEXT", out)
        self.assertIn("render_", out)
        self.assertIn("re-export", out)
        self.assertIn("responsibility", out)

    def test_python_advice_mentions_when_one_item_is_alone_over_the_limit(self):
        text = "X = '" + "a" * (LIMIT_BYTES + 100) + "'\n"
        out = self.blocked("a.py", text)
        self.assertIn("alone", out)

    def test_test_file_advice_splits_by_behaviour(self):
        body = "".join(
            f"class TestThing{c}(unittest.TestCase):\n"
            + "".join(
                f"    def test_{i}(self):\n        assert '{'k' * 200}'\n\n"
                for i in range(40)
            )
            + "\n"
            for c in range(3)
        )
        out = self.blocked("tests/test_big.py", "import unittest\n\n\n" + body)
        self.assertIn("TestThing0", out)
        self.assertIn("behaviour", out)
        self.assertIn("test_big_", out)

    def test_markdown_advice_lists_headings_and_ignores_code_fences(self):
        sections = "".join(
            f"## Section {i}\n\n" + ("text line\n" * 600) + "\n"
            for i in range(4)
        )
        text = "# Top\n\n```\n# not a heading\n```\n\n" + sections
        out = self.blocked("plan.md", text)
        self.assertIn("## Section 0", out)
        self.assertNotIn("not a heading", out)
        self.assertRegex(out, r"Section 1.*lines \d+-\d+")
        self.assertIn("index", out)

    def test_json_advice_lists_top_level_keys(self):
        import json

        data = {f"key_{i}": ["v" * 100] * 30 for i in range(10)}
        out = self.blocked("big.json", json.dumps(data, indent=2) + "\n")
        self.assertIn("key_3", out)
        self.assertIn("top-level key", out)

    def test_json_array_advice_names_chunking(self):
        import json

        data = [{"id": i, "v": "v" * 100} for i in range(300)]
        out = self.blocked("rows.json", json.dumps(data, indent=2) + "\n")
        self.assertIn("300 items", out)

    def test_html_advice_lists_script_and_style_blocks(self):
        text = (
            "<html>\n<head>\n<style>\n"
            + "a{color:red}\n" * 1500
            + "</style>\n</head>\n<body>\n<script>\n"
            + "var a = 1;\n" * 600
            + "</script>\n</body>\n</html>\n"
        )
        out = self.blocked("page.html", text)
        self.assertRegex(out, r"<style>.*lines 3-\d+")
        self.assertIn("<script>", out)
        self.assertIn(".js", out)

    def test_css_and_js_and_generic_advice_exist(self):
        css = (
            "/* section a */\n"
            + "a{color:red}\n" * 1800
            + "/* section b */\nb{x:y}\n"
        )
        js = (
            "function alpha(){\n"
            + "  var q = 1;\n" * 1800
            + "}\nfunction beta(){}\n"
        )
        txt = "line\n" * 5000
        self.assertIn("section a", self.blocked("a.css", css))
        out = self.blocked("a.js", js)
        self.assertIn("alpha", out)
        self.assertIn("export", out)
        self.assertIn("vendored", self.blocked("a.txt", txt))

    def test_long_list_is_capped_but_every_file_is_named(self):
        for i in range(14):
            self.repo.write(f"f{i:02d}.txt", exact(LIMIT_BYTES + 40))
        self.repo.add(*[f"f{i:02d}.txt" for i in range(14)])
        rc, out = self.repo.commit()
        self.assertNotEqual(rc, 0)
        for i in range(14):
            self.assertIn(f"f{i:02d}.txt", out)
        self.assertIn("14 files", out)
        self.assertLess(out.count("How to split"), 14)

    def test_a_class_over_the_limit_alone_lists_its_largest_methods(self):
        methods = "".join(
            f"    def method_{i}(self):\n        return '{'m' * (200 + i)}'\n\n"
            for i in range(120)
        )
        out = self.blocked("big_class.py", "class Huge:\n" + methods)
        self.assertIn("class Huge is over the limit alone", out)
        self.assertIn("Largest methods of class Huge", out)
        self.assertRegex(out, r"def method_119: lines \d+-\d+")


if __name__ == "__main__":
    unittest.main()
