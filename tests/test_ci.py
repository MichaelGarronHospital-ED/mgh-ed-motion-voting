"""The GitHub Actions workflow (.github/workflows/tests.yml), read as a file.

GitHub Pages publishes main about a minute after a merge, so the tests on main
must run to the end every time (a later merge never cancels them), and the two
jobs keep the names main's ruleset requires (written in CLAUDE.md). Renaming a
job would leave the ruleset waiting for a check that never reports.
"""
import re
import unittest

import harness as h

WORKFLOW = h.REPO / ".github" / "workflows" / "tests.yml"


def concurrency():
    m = re.search(r"^concurrency:\n((?:[ ]+.*\n)+)", WORKFLOW.read_text(), re.M)
    assert m, "tests.yml has no concurrency block"
    return dict(re.findall(r"^\s+([\w-]+):\s*(.+?)\s*$", m.group(1), re.M))


def job_names():
    """The name of each job (four spaces in, under jobs:), not of its steps."""
    jobs = WORKFLOW.read_text().split("\njobs:\n", 1)[1]
    return re.findall(r"^    name:\s*(.+?)\s*$", jobs, re.M)


def required_checks():
    """The checks CLAUDE.md says main's ruleset requires, in backticks on one line."""
    for line in (h.REPO / "CLAUDE.md").read_text().splitlines():
        if "Required checks" in line:
            return re.findall(r"`([^`]+)`", line)
    return []


class TestWorkflow(unittest.TestCase):
    def test_a_run_on_main_is_never_cancelled(self):
        c = concurrency()
        cancel = c.get("cancel-in-progress", "")
        self.assertNotEqual(cancel, "true", "a later merge would cancel the tests of the one before")
        self.assertIn("refs/heads/main", cancel)
        # Each run on main has its own group, so a third merge cannot even
        # replace a second one still waiting to start.
        self.assertIn("github.sha", c.get("group", ""))
        self.assertIn("refs/heads/main", c.get("group", ""))

    def test_the_jobs_are_the_required_checks(self):
        self.assertEqual(job_names(), ["Database rules (Firestore emulator)",
                                       "Browser tests (Playwright, Firebase stubbed)"])
        self.assertEqual(sorted(required_checks()), sorted(job_names()),
                         "CLAUDE.md's 'Required checks' line must name both jobs exactly")

    def test_ci_runs_every_test_set(self):
        wf = WORKFLOW.read_text()
        self.assertIn("npm test", wf)
        self.assertIn("node stress.mjs --check", wf)
        self.assertIn("node admin.mjs --check", wf)
        self.assertIn("node mutants.mjs", wf)
        self.assertIn("python -m unittest discover -s tests", wf)

    def test_ci_knows_the_live_release_and_the_firebase_version_exists(self):
        """test_versions.py compares with origin/main, which a CI checkout of a
        branch does not have; and the tests stub Firebase whatever its version,
        so CI asks gstatic that the version js/db.js names exists."""
        browser = WORKFLOW.read_text().split("\n  browser:\n", 1)[1]
        fetch = browser.index("origin +main:refs/remotes/origin/main")
        self.assertLess(fetch, browser.index("python -m unittest discover -s tests"))
        self.assertIn("curl -fsI", browser)
        self.assertIn("js/db.js", browser)

    def test_ci_has_the_whole_history(self):
        """test_accounts (the ED list never shrinks), test_versions (no version
        below one in history) and rules.version (older rules from git) read git
        history and skip in a shallow clone. Both jobs check out everything,
        and the fetch of main does not make the clone shallow again."""
        wf = WORKFLOW.read_text()
        for job in ("rules", "browser"):
            body = re.split(r"\n  [a-z]+:\n", wf.split(f"\n  {job}:\n", 1)[1])[0]
            checkout = re.search(r"- uses: actions/checkout@\S+.*\n((?:\s{8,}.*\n)*)", body)
            self.assertIsNotNone(checkout, job)
            self.assertRegex(checkout.group(1), r"fetch-depth:\s*0\b", job)
        self.assertNotRegex(wf, r"git fetch[^\n]*--depth")


if __name__ == "__main__":
    unittest.main()
