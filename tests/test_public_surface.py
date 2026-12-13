"""What the public repo and the public pages show, checked without a browser (voting-21).

The repo is public and every page is served to anyone with the address, so:

- No spreadsheet or document export is tracked (the staff voting sheet was once).
- js/roster.js gives points per name and nothing else: no reason for any group
  (shifts, status) and no spellings copied from a staff sheet.
- Test files never type a name from the roster: the browser tests read names
  from harness.py (which reads js/roster.js), the rules tests use made-up names.
- No tracked file names a personal mail account.
- Every page asks search engines not to list it.
- The notes never call the Admin console's address a protection: it is linked
  publicly, and the Admin password and the rules are the only fences.
"""
import pathlib
import re
import subprocess
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent


def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True,
                         text=True, check=True).stdout
    return [line for line in out.splitlines() if line]


def roster_names():
    src = (REPO / "js" / "roster.js").read_text()
    names = []
    for group in ("GROUP1", "GROUP2", "COURTESY"):
        body = re.search(group + r"\s*=\s*\[(.*?)\]", src, re.S).group(1)
        names += re.findall(r'"([^"]+)"', body)
    return names


def slugify(name):
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", name.strip().lower()))


def comments(src):
    return "\n".join(re.findall(r"//.*|/\*.*?\*/", src, re.S))


class TestPublicSurface(unittest.TestCase):
    def test_no_spreadsheets_or_documents_tracked(self):
        bad = [f for f in tracked() if f.lower().endswith((".xlsx", ".xls", ".docx", ".doc", ".csv"))]
        self.assertEqual(bad, [])

    def test_roster_comments_give_no_reasons(self):
        notes = comments((REPO / "js" / "roster.js").read_text())
        for word in ("shift", "provisional", "secondary", "sheet", "active staff"):
            self.assertFalse(word in notes.lower(), f"js/roster.js comment mentions {word!r}")

    def test_tests_use_no_roster_names(self):
        names = roster_names()
        self.assertGreater(len(names), 40)
        needles = set(names) | {slugify(n) for n in names}
        hits = {}
        for f in tracked():
            if not f.startswith("tests/") or f == "tests/harness.py":
                continue
            path = REPO / f
            if path.suffix not in (".py", ".mjs", ".js", ".json", ".md", ".html"):
                continue
            text = path.read_text()
            found = sorted(n for n in needles if re.search(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", text))
            if found:
                hits[f] = found
        self.assertEqual(hits, {}, "use made-up names, or harness.GROUP1 / GROUP2 / COURTESY")

    def test_no_personal_mail_address(self):
        needle = "@" + "gmail.com"           # split, so this file does not match itself
        for f in tracked():
            if f == "CHANGES.md":       # history notes, not instructions
                continue
            try:
                text = (REPO / f).read_text()
            except (UnicodeDecodeError, IsADirectoryError):
                continue
            self.assertFalse(needle in text.lower(), f)

    def test_pages_ask_not_to_be_listed(self):
        pages = sorted(p for p in REPO.glob("*.html"))
        self.assertGreaterEqual(len(pages), 3)
        for page in pages:
            self.assertTrue(re.search(r'<meta name="robots" content="noindex[^"]*"', page.read_text()),
                            f"{page.name} has no robots noindex tag")

    def test_notes_do_not_call_the_admin_address_a_secret(self):
        for name in ("CLAUDE.md", "README.md"):
            text = (REPO / name).read_text().lower()
            for word in ("unguessable", "obscure"):
                self.assertFalse(word in text, f"{name} says {word!r}")


if __name__ == "__main__":
    unittest.main()
