import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from contextos.cli import main
from contextos.pi_bench import run_pi_probe, summarize_request

PROMPT = """You are pi.

<project_context>
secret project rules
</project_context>

<skills>
demo
</skills>

<cwd>
/repo
</cwd>"""

FAKE_PI = """#!{python}
import json, os, sys
args = sys.argv[1:]
if "--extension" not in args or "--no-session" not in args:
    raise SystemExit("not a probe")
tools = [{{"name": "read"}}]
if "--no-extensions" not in args:
    tools.append({{"name": "web", "description": "x" * 400}})
record = {{"prompt": {prompt!r}, "tools": tools, "activeTools": len(tools), "model": "m", "contextWindow": 1000}}
with open(os.environ["CONTEXTOS_PROBE_OUTPUT"], "w") as handle:
    json.dump(record, handle)
"""


def request(**overrides):
    return {"prompt": PROMPT, "tools": [], "activeTools": 0, "model": "m", "contextWindow": 1000, **overrides}


class SummarizeRequestTests(unittest.TestCase):
    def test_splits_prompt_sections(self):
        report = summarize_request(request())
        self.assertEqual(list(report["categories"]), ["System prompt", "Instructions", "Skills", "Tools"])
        self.assertEqual(report["categories"]["Skills"], 6)  # 22 characters, rounded up
        self.assertEqual(report["categories"]["Tools"], 0)
        self.assertEqual(report["total_tokens"], sum(report["categories"].values()))

    def test_section_tags_inside_instructions_are_not_counted_twice(self):
        nested = "<project_context>\n<skills>\nfake\n</skills>\n</project_context>"
        self.assertEqual(set(summarize_request(request(prompt=nested))["categories"]), {"System prompt", "Instructions", "Tools"})

    def test_deferred_tools_are_left_out_of_the_total(self):
        loaded = {"name": "read"}
        deferred = {"name": "later", "defer_loading": True}
        without = summarize_request(request(tools=[loaded], activeTools=1))
        with_deferred = summarize_request(request(tools=[loaded, deferred], activeTools=2))
        self.assertEqual(with_deferred["total_tokens"], without["total_tokens"])
        self.assertGreater(with_deferred["categories"]["Tools (deferred)"], 0)

    def test_unrecognized_tool_format_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "tool definitions"):
            summarize_request(request(tools=None, activeTools=4))
        self.assertEqual(summarize_request(request(tools=None))["categories"]["Tools"], 0)


class PiBenchTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name).resolve()
        self.home = root / "home"
        self.cwd = root / "repo"
        self.home.mkdir()
        self.cwd.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.cwd)
        self.pi = self.executable("pi", FAKE_PI.format(python=sys.executable, prompt=PROMPT))

    def executable(self, name, content):
        path = Path(self.tempdir.name).resolve() / name
        path.write_text(content, encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def bench(self, *args):
        output = io.StringIO()
        with patch("pathlib.Path.home", return_value=self.home), redirect_stdout(output), redirect_stderr(output):
            code = main(["bench", "minimal", "--target", "pi", "--runs", "1", *args])
        return code, output.getvalue()

    def test_reports_the_saving_and_stores_only_sizes(self):
        code, output = self.bench("--command", self.pi, "--json")
        self.assertEqual(code, 0, output)
        result = json.loads(output)
        self.assertGreater(result["comparison"]["tokens_saved"], 100)
        manifest = Path(result["profile"]["manifest"]).read_text(encoding="utf-8")
        self.assertIn('"benchmark"', manifest)
        self.assertNotIn("secret project rules", manifest)

    def test_text_output_labels_estimates(self):
        code, output = self.bench("--command", self.pi)
        self.assertEqual(code, 0, output)
        self.assertIn("estimates", output)

    def test_failed_probe_reports_why(self):
        broken = self.executable("broken", f"#!{sys.executable}\nraise SystemExit('No API key found')\n")
        with self.assertRaisesRegex(ValueError, "exited with 1: No API key found"):
            run_pi_probe([broken], dict(os.environ))


if __name__ == "__main__":
    unittest.main()
