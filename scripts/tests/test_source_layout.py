import contextlib
import importlib.machinery
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "check-source-layout"
LOADER = importlib.machinery.SourceFileLoader("check_source_layout", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
layout = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(layout)


class SourceLayoutTests(unittest.TestCase):
    def check_source(self, source: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "component" / "src" / "lib.rs"
            path.parent.mkdir(parents=True)
            path.write_text(source, encoding="utf-8")
            output = io.StringIO()
            with mock.patch.object(layout, "ROOT", root):
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                    status = layout.main()
            return status, output.getvalue()

    def test_inline_modules_are_rejected_through_comments_and_attributes(self):
        for source in [
            "#[cfg(test)] mod tests {}",
            "#[cfg(test)]\n \t\nmod tests {}",
            "#[cfg(test)] // explanation\nmod tests {}",
            "#[cfg(test)] /* explanation */ mod tests {}",
            '#[cfg(test)] /* first */ #[allow(dead_code)] /* second */ '
            '#[path = "tests.rs"] pub(crate) mod tests {}',
        ]:
            with self.subTest(source=source):
                status, output = self.check_source(source)
                self.assertEqual(status, 1)
                self.assertIn("inline #[cfg(test)] module body is not allowed", output)

    def test_external_modules_remain_allowed(self):
        for source in [
            "#[cfg(test)]\nmod tests;\n",
            '#[cfg(test)] /* explanation */\n#[path = "../tests.rs"]\n'
            "pub(crate) mod tests;\n",
            '#[cfg(test)]\n// explanation\n#[path = "../tests.rs"]\nmod tests;\n',
        ]:
            with self.subTest(source=source):
                status, output = self.check_source(source)
                self.assertEqual(status, 0, output)

    def test_production_modules_are_allowed(self):
        status, output = self.check_source("pub(crate) mod implementation {}\n")
        self.assertEqual(status, 0, output)

    def test_nested_comments_and_attribute_delimiters(self):
        for source in [
            "#[cfg(test)] /* outer /* inner */ tail */ mod tests {}",
            '#[cfg(test)] #[doc = "] is quoted"] mod tests {}',
            r'#[cfg(test)] #[doc = "escaped \" ] inside"] mod tests {}',
            "#[cfg(test)] #[attribute([one, [two]])] mod tests {}",
            "#[cfg(test)] #[attribute(/* outer /* inner */ tail */ [one])] mod tests {}",
            "#[cfg(test)] #[cfg(test)] pub(in crate::module) mod tests {}",
        ]:
            with self.subTest(source=source):
                self.assertTrue(layout.has_inline_test_module(source))

    def test_module_boundaries_and_unterminated_decorations(self):
        for source in [
            "#[cfg(test)] module tests {}",
            "#[cfg(test)] mod_tests {}",
            "#[cfg(test)] pubmod tests {}",
            "#[cfg(test)] mod tests;",
            "#[cfg(test)] /* unclosed /* nested */",
            "#[cfg(test)] #[attribute([one])",
            '#[cfg(test)] #[doc = "unclosed ] mod tests {}',
        ]:
            with self.subTest(source=source):
                self.assertFalse(layout.has_inline_test_module(source))
        self.assertTrue(
            layout.has_inline_test_module(
                "#[cfg(test)] mod external; #[cfg(test)] mod inline {}"
            )
        )

    def test_long_comments_and_unterminated_comments_finish(self):
        command = [
            sys.executable,
            "-c",
            "import runpy, sys; "
            "detect = runpy.run_path(sys.argv[1])['has_inline_test_module']; "
            "print(int(detect(sys.stdin.read())))",
            str(SCRIPT),
        ]
        for source, expected in [
            ("#[cfg(test)]/*" + "*//*" * 100_000, "0\n"),
            ("#[cfg(test)] /*" + "x" * 100_000, "0\n"),
            ("#[cfg(test)]" + " /* comment */ " * 100_000 + "mod tests {}", "1\n"),
            ("#[cfg(test)]" + "/*" * 100_000, "0\n"),
            ("#[cfg(test)]" * 100_000 + "mod tests;", "0\n"),
            ("#[cfg(test)]" * 100_000 + "mod tests {}", "1\n"),
        ]:
            with self.subTest(expected=expected, length=len(source)):
                result = subprocess.run(
                    command,
                    input=source,
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=10,
                )
                self.assertEqual(result.stdout, expected)


if __name__ == "__main__":
    unittest.main()
