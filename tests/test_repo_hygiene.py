"""How the repo is published and run, checked without a browser (voting-21).

- GitHub Pages copies the files as they are (`.nojekyll`), so no Markdown note
  becomes a web page and no text in a note can stop a deploy.
- The rules are published with the Firebase tool pinned by tests/rules'
  lockfile, never with whatever `npx` downloads that day.
- The docs warn against renaming the org or the old personal account, not only
  the repo: Pages does not redirect, and the old name is free for anyone.
- The committed Claude settings do not let every shell command run unasked.
"""
import json
import pathlib
import re
import subprocess
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
DOCS = ("CLAUDE.md", "README.md", "tests/README.md", "firestore.rules")


def read(name):
    return (REPO / name).read_text()


class TestRepoHygiene(unittest.TestCase):
    def test_pages_skip_jekyll(self):
        self.assertTrue((REPO / ".nojekyll").is_file(), ".nojekyll is missing")
        tracked = subprocess.run(["git", "ls-files", "--error-unmatch", ".nojekyll"],
                                 cwd=REPO, capture_output=True, text=True)
        self.assertEqual(tracked.returncode, 0, ".nojekyll is not committed")
        self.assertIn(".nojekyll", read("CLAUDE.md"))
        self.assertIn(".nojekyll", read("README.md"))

    def test_rules_deploy_uses_the_pinned_firebase(self):
        for name in DOCS:
            self.assertFalse("npx firebase-tools" in read(name), name)
            self.assertIsNone(re.search(r"npx firebase\b", read(name)), name)
        for name in ("CLAUDE.md", "README.md"):
            self.assertIn("./tests/rules/node_modules/.bin/firebase deploy --only firestore:rules",
                          read(name), name)
        self.assertIn("./tests/rules/node_modules/.bin/firebase login", read("README.md"))
        lock = json.loads(read("tests/rules/package-lock.json"))
        version = lock["packages"]["node_modules/firebase-tools"]["version"]
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")

    def test_docs_warn_against_renaming_the_org(self):
        for name in ("CLAUDE.md", "README.md"):
            text = " ".join(read(name).split())
            self.assertTrue(re.search(r"[Nn]ever rename[^.]*\bthe org\b", text), name)
            self.assertTrue(re.search(r"[Nn]ever rename[^.]*DrAlvinYang", text), name)
            self.assertIn("placeholder", text, name)

    # Alvin applies the change to .claude/settings.json himself (it changes Claude's
    # own permissions). Once he has, this test passes and unittest reports an
    # unexpected success, which fails the run: then remove the line below.
    @unittest.expectedFailure
    def test_claude_settings_do_not_allow_every_command(self):
        perms = json.loads(read(".claude/settings.json"))["permissions"]
        self.assertNotIn("Bash", perms.get("allow", []))
        self.assertNotIn("Bash(*)", perms.get("allow", []))
        guarded = perms.get("ask", []) + perms.get("deny", [])
        self.assertTrue(any("git push" in r for r in guarded), guarded)
        self.assertTrue(any("firebase" in r and "deploy" in r for r in guarded), guarded)


if __name__ == "__main__":
    unittest.main()
