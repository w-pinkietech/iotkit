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

    def test_long_comments_and_unterminated_comments_finish(self):
        command = [
            sys.executable,
            "-c",
            "import runpy, sys; "
            "pattern = runpy.run_path(sys.argv[1])['INLINE_TEST_MODULE']; "
            "print(int(bool(pattern.search(sys.stdin.read()))))",
            str(SCRIPT),
        ]
        for source, expected in [
            ("#[cfg(test)]/*" + "*//*" * 100_000, "0\n"),
            ("#[cfg(test)] /*" + "x" * 100_000, "0\n"),
            ("#[cfg(test)]" + " /* comment */ " * 100_000 + "mod tests {}", "1\n"),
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
