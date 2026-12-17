"""Set the site version everywhere in one go (dev tool, never shipped).

    python3 tests/set_version.py --snapshot      # once per release, before changing js/
    python3 tests/set_version.py --snapshot voting-step-9   # the release before, if not live yet
    python3 tests/set_version.py voting-10

Writes version.txt and js/version.js, puts ?v=<version> on every relative
module import in js/ and on each page's script and stylesheet tags, and writes
<meta name="mv-version" content="<version>"> in each page. The number must be
higher than the live one (origin/main, fetched first): a rollback goes forward
too, as the next number. test_versions.py checks.

GitHub Pages ignores ?v=, and a browser keeps each file up to 10 minutes, so
for a while after a deploy a browser can still run some files of the live
release next to this one's (a cached page with new scripts, or a cached module
next to a new one). What makes that safe:
- --snapshot records, from what is live (origin/main, fetched first), every name
  each page module imports from each other module, every name a module passes
  on with `export * from` (under the file that defines it), and the js/ file
  each page loads, in tests/previous-imports.json. test_versions.py then checks
  this release still exports all of them and still has those files (removing
  an export is safe only one release after the last module that used it is
  gone), and that the live pages work with this release's scripts.
- each page's code compares the page's mv-version with its own and says
  "This page is a mix of two versions. Reload." when they differ.
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = ("index.html", "screen.html", "admin-9f4k2x7q.html")


def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout


def fetch_live():
    """Bring origin/main up to date: the live release is what GitHub has now."""
    try:
        git("fetch", "origin", "main")
    except subprocess.CalledProcessError as e:
        sys.exit("Could not fetch origin/main (" + (e.stderr.strip() or "no answer") + "). "
                 "Connect to the internet and run this again: the live release must be known.")


def num(v):
    m = re.fullmatch(r"voting-(\d+)", v.strip())
    return int(m.group(1)) if m else None


def check_higher(version, live):
    """Versions only go up, so open pages are told to reload and the export check runs on a rollback too."""
    if num(live) is not None and num(version) <= num(live):
        sys.exit(f"{version} must be higher than the live {live}; a rollback goes forward too "
                 f"(revert, then python3 tests/set_version.py voting-{num(live) + 1}).")


META = re.compile(r'<meta name="mv-version" content="[^"]*"\s*/>')


def with_meta(html, version):
    """The page with <meta name="mv-version" content="<version>" /> (after the charset line)."""
    tag = f'<meta name="mv-version" content="{version}" />'
    if META.search(html):
        return META.sub(tag, html, count=1)
    return re.sub(r'(\n([ \t]*)<meta charset="[^"]*"\s*/?>)', lambda m: f"{m.group(1)}\n{m.group(2)}{tag}", html, count=1)


def main(version):
    if not re.fullmatch(r"voting-\d+", version):
        sys.exit("version must look like voting-10")
    fetch_live()
    check_higher(version, git("show", "origin/main:version.txt"))
    (ROOT / "version.txt").write_text(version + "\n")
    vjs = ROOT / "js/version.js"
    vjs.write_text(re.sub(r'export const VERSION = "[^"]*";', f'export const VERSION = "{version}";', vjs.read_text(), count=1))
    spec = re.compile(r'''((?:from|import)\s*\(?\s*["'])(\./[a-z0-9-]+\.js)(?:\?v=[^"']*)?(["'])''')
    for f in sorted((ROOT / "js").glob("*.js")):
        f.write_text(spec.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={version}{m.group(3)}", f.read_text()))
    tag = re.compile(r'''((?:src|href)=")((?:js/[a-z0-9-]+\.js)|(?:css/[a-z0-9-]+\.css))(?:\?v=[^"]*)?(")''')
    for p in PAGES:
        f = ROOT / p
        f.write_text(with_meta(tag.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={version}{m.group(3)}", f.read_text()), version))
    print("version set to", version)


def exports_of(src):
    """Every name a module exports itself (export function/const/let/class NAME,
    export { a, b as c }); not what it passes on with export *."""
    names = re.findall(r"^export\s+(?:async\s+)?(?:function\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)", src, re.M)
    for m in re.finditer(r"^export\s*\{([^}]*)\}", src, re.M):
        names += [n.strip().split(" as ")[-1].strip() for n in m.group(1).split(",") if n.strip()]
    return names


def snapshot(ref="origin/main"):
    if ref == "origin/main":
        fetch_live()
    need = {}
    files = git("ls-tree", "--name-only", ref, "js/").split()
    for f in files:
        src = git("show", f"{ref}:{f}")
        for m in re.finditer(r'import\s*\{([^}]*)\}\s*from\s*["\']\./([a-z0-9-]+\.js)(?:\?v=[^"\']*)?["\']', src):
            names = [n.strip().split(" as ")[0] for n in m.group(1).split(",") if n.strip()]
            need.setdefault(m.group(2), set()).update(names)
        # A name passed on with export * (db.js passes on count.js) is imported
        # from the file that defines it: record all of that file's names there.
        for target in re.findall(r'export\s*\*\s*from\s*["\']\./([a-z0-9-]+\.js)', src):
            need.setdefault(target, set()).update(exports_of(git("show", f"{ref}:js/{target}")))
    pages = {}
    for p in PAGES:
        # The page's module (js/boot.js, a plain script before it since voting-23, is not its code).
        m = re.search(r'<script type="module"[^>]*\bsrc="(js/[a-z0-9-]+\.js)', git("show", f"{ref}:{p}"))
        if m:
            pages[p] = m.group(1)
    out = {"from": git("show", f"{ref}:version.txt").strip(),
           "imports": {k: sorted(v) for k, v in sorted(need.items())},
           "pages": pages}
    (ROOT / "tests/previous-imports.json").write_text(json.dumps(out, indent=1) + "\n")
    print("recorded the imports of", out["from"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--snapshot"]:
        snapshot(*sys.argv[2:3])       # optional: another ref than origin/main
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else "")
