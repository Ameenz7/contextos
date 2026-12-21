import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from contextos.bench import compare_reports, loaded_tokens, parse_context_report, parse_token_count
from contextos.cli import main

REPORT = """## Context Usage

**Model:** claude-opus-5-5
**Tokens:** {total} / 1m (2%)

### Estimated usage by category

| Category | Tokens | Percentage |
|----------|--------|------------|
| System prompt | 2.8k | 0.3% |
| System tools | 8.6k | 0.9% |
{mcp}| Skills | {skills} | 0.8% |
| Free space | 943.8k | 94.4% |
| Autocompact buffer | 33k | 3.3% |

### Skills

| Skill | Source | Tokens |
|-------|--------|--------|
| demo | User | ~220 |
"""

FULL = REPORT.format(
    total="23.2k",
    mcp="| MCP tools | 678 | 0.1% |\n| MCP tools (deferred) | 40.9k | 4.1% |\n",
    skills="8.3k",
)
MINIMAL = REPORT.format(total="11.5k", mcp="", skills="92")

FAKE_CLAUDE = """#!{python}
import json, sys
args = sys.argv[1:]
if args[:2] == ["plugin", "list"]:
    print("[]")
    raise SystemExit(0)
reports = json.load(open({reports!r}))
if "--strict-mcp-config" in args:
    print(reports["minimal"])
else:
    # Simulate connectors that sometimes finish loading after /context runs.
    counter = {reports!r} + ".calls"
    try:
        calls = int(open(counter).read())
    except OSError:
        calls = 0
    open(counter, "w").write(str(calls + 1))
    sequence = reports.get("full_sequence", ["full"])
    print(reports[sequence[calls % len(sequence)]])
"""

FULL_PARTIAL = REPORT.format(total="22.5k", mcp="| MCP tools (deferred) | 4k | 0.4% |\n", skills="8.3k")


class ParseTests(unittest.TestCase):
    def test_parse_token_count(self):
        self.assertEqual(parse_token_count("224"), 224)
        self.assertEqual(parse_token_count("2.8k"), 2800)
        self.assertEqual(parse_token_count("~1.5m"), 1_500_000)

    def test_parse_context_report_reads_only_category_table(self):
        report = parse_context_report(FULL)
        self.assertEqual(report["total_tokens"], 23_200)
        self.assertEqual(report["context_window"], 1_000_000)
        self.assertEqual(report["categories"]["MCP tools"], 678)
        self.assertNotIn("demo", report["categories"])

    def test_parse_rejects_unexpected_output(self):
        with self.assertRaises(ValueError):
            parse_context_report("error: not logged in")

    def test_compare_ignores_free_space_and_fills_missing_rows(self):
        comparison = compare_reports(parse_context_report(FULL), parse_context_report(MINIMAL))
        categories = {row["category"]: row for row in comparison["rows"]}
        self.assertNotIn("Free space", categories)
        self.assertEqual(categories["MCP tools"]["profile"], 0)
        self.assertEqual(comparison["tokens_saved"], 11_700)
        self.assertEqual(comparison["percent_saved"], 50.4)


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.home = root / "home"
        self.cwd = root / "repo"
        self.bin = root / "bin"
        for path in (self.home, self.cwd, self.bin):
            path.mkdir()
        self.reports = root / "reports.json"
        self.write_reports({"full": FULL, "minimal": MINIMAL})
        reports = self.reports
        fake = self.bin / "claude"
        fake.write_text(FAKE_CLAUDE.format(python=sys.executable, reports=str(reports)), encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.old_cwd = os.getcwd()
        os.chdir(self.cwd)

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.tempdir.cleanup()

    def write_reports(self, reports):
        self.reports.write_text(json.dumps(reports), encoding="utf-8")

    def run_cli(self, args, path=None):
        output = io.StringIO()
        errors = io.StringIO()
        path = path or f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"
        with patch("pathlib.Path.home", return_value=self.home), patch.dict(os.environ, {"PATH": path}), redirect_stdout(output), redirect_stderr(errors):
            return_code = main(args)
        self.stderr = errors.getvalue()
        return return_code, output.getvalue()


class BenchCliTests(CliTestCase):
    def test_bench_compares_profiles_and_records_manifests(self):
        return_code, output = self.run_cli(["bench", "minimal", "--json"])
        self.assertEqual(return_code, 0)
        data = json.loads(output)
        self.assertEqual(data["comparison"]["tokens_saved"], 11_700)
        self.assertEqual(data["profile"]["argv"][-2:], ["-p", "/context"])
        for key in ("baseline", "profile"):
            manifest = json.loads(Path(data[key]["manifest"]).read_text(encoding="utf-8"))
            self.assertIn("benchmark", manifest)
        self.assertEqual(
            json.loads(Path(data["profile"]["manifest"]).read_text(encoding="utf-8"))["benchmark"]["total_tokens"],
            11_500,
        )

    def test_bench_text_output(self):
        return_code, output = self.run_cli(["bench", "minimal"])
        self.assertEqual(return_code, 0)
        self.assertIn("minimal saves 11,700 tokens (50.4%)", output)

    def test_bench_keeps_the_run_with_most_context_and_warns(self):
        self.write_reports({"full": FULL, "full_partial": FULL_PARTIAL, "minimal": MINIMAL,
                            "full_sequence": ["full_partial", "full", "full_partial"]})
        return_code, output = self.run_cli(["bench", "minimal", "--json"])
        self.assertEqual(return_code, 0)
        baseline = json.loads(output)["baseline"]
        self.assertEqual(baseline["total_tokens"], 23_200)
        self.assertEqual([run["total_tokens"] for run in baseline["runs"]], [22_500, 23_200, 22_500])
        self.assertGreater(baseline["variation_percent"], 0)
        self.assertIn("warning: full varied", self.stderr)
        self.assertNotIn("warning: minimal", self.stderr)

    def test_bench_runs_option(self):
        self.write_reports({"full": FULL, "full_partial": FULL_PARTIAL, "minimal": MINIMAL,
                            "full_sequence": ["full_partial", "full"]})
        _, output = self.run_cli(["bench", "minimal", "--runs", "1", "--json"])
        self.assertEqual(len(json.loads(output)["baseline"]["runs"]), 1)
        self.assertEqual(json.loads(output)["baseline"]["total_tokens"], 22_500)
        self.assertEqual(self.stderr, "")
        self.assertEqual(self.run_cli(["bench", "minimal", "--runs", "0"])[0], 2)

    def test_loaded_tokens_includes_deferred_rows(self):
        report = {"categories": {"Skills": 100, "MCP tools (deferred)": 900, "Free space": 5000}}
        self.assertEqual(loaded_tokens(report), 1000)


class DoctorTests(CliTestCase):
    def test_doctor_passes_without_optional_config(self):
        return_code, output = self.run_cli(["doctor"])
        self.assertEqual(return_code, 0)
        self.assertIn("project_config: not set, optional", output)

    def test_doctor_fails_without_claude(self):
        empty = Path(self.tempdir.name) / "empty-bin"
        empty.mkdir()
        return_code, output = self.run_cli(["doctor"], path=str(empty))
        self.assertEqual(return_code, 1)
        self.assertIn("claude_cli: missing", output)


if __name__ == "__main__":
    unittest.main()
