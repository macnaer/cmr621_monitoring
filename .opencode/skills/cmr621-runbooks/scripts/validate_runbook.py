#!/usr/bin/env python3
"""Static checks for the CMR621 alert runbooks in docs/runbooks.

Usage:
    python .opencode/skills/cmr621-runbooks/scripts/validate_runbook.py FILE [...]

The script verifies the HTML well formedness, the shared stylesheet, the
landmarks that t2.css styles and the absence of inline code or external
assets. It needs no third party package.
"""

from html.parser import HTMLParser
from pathlib import Path
import sys

VOID = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}

LANDMARKS = ("t2-shell", "t2-scanlines", "t2-hud", "t2-meta", "t2-footer")
STATE_VARIANTS = ("t2-state--warning", "t2-state--critical",
                  "t2-state--ok", "t2-state--unknown")


class RunbookParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.classes = set()
        self.h1 = 0
        self.panels = 0
        self.panel_titles = 0
        self.state_variants = 0
        self.stylesheet = None
        self.inline_code = 0
        self.external_assets = []
        self.title = ""
        self.lang = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.lang = attrs.get("lang")
        if tag == "title":
            self.stack.append((tag, self.getpos()))
            return
        if tag == "style":
            self.inline_code += 1
        if tag == "script":
            self.inline_code += 1
        if tag in ("img", "script") and attrs.get("src", "").startswith(("http://", "https://")):
            self.external_assets.append(attrs["src"])
        if tag == "link":
            href = attrs.get("href", "")
            if attrs.get("rel") == "stylesheet":
                self.stylesheet = href
            if href.startswith(("http://", "https://")):
                self.external_assets.append(href)
        for name in attrs.get("class", "").split():
            self.classes.add(name)
        if tag == "h1":
            self.h1 += 1
        if "t2-panel" in attrs.get("class", "").split():
            self.panels += 1
        if "t2-panel__title" in attrs.get("class", "").split():
            self.panel_titles += 1
        if any(v in attrs.get("class", "").split() for v in STATE_VARIANTS):
            self.state_variants += 1
        if tag not in VOID:
            self.stack.append((tag, self.getpos()))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack:
            self.errors.append(f"unexpected </{tag}> at {self.getpos()}")
            return
        if self.stack[-1][0] == tag:
            self.stack.pop()
            return
        self.errors.append(
            f"mismatch </{tag}> at {self.getpos()}, open {self.stack[-1]}"
        )
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.stack and self.stack[-1][0] == "title":
            self.title += data


def check(path):
    errors = []
    if not path.is_file():
        return [f"{path}: not found"]

    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as err:
        return [f"{path}: not UTF-8: {err}"]

    parser = RunbookParser()
    parser.feed(text)
    parser.close()
    errors.extend(f"{path}: {e}" for e in parser.errors)
    errors.extend(
        f"{path}: unclosed <{tag}> opened at {pos}"
        for tag, pos in parser.stack
    )

    if parser.lang != "en":
        errors.append(f"{path}: <html lang=\"en\"> is required")

    if not parser.title.strip():
        errors.append(f"{path}: missing <title>")

    if parser.stylesheet is None:
        errors.append(f"{path}: no linked stylesheet")
    elif not parser.stylesheet.endswith("t2.css"):
        errors.append(
            f"{path}: the stylesheet must be the shared t2.css, "
            f"found {parser.stylesheet}"
        )
    elif not (path.parent / parser.stylesheet).is_file():
        errors.append(f"{path}: stylesheet {parser.stylesheet} does not exist")

    missing = [name for name in LANDMARKS if name not in parser.classes]
    if missing:
        errors.append(f"{path}: missing landmarks: {', '.join(missing)}")

    if parser.h1 != 1:
        errors.append(f"{path}: expected exactly one <h1>, found {parser.h1}")

    if parser.panels < 3:
        errors.append(f"{path}: expected at least 3 t2-panel sections, "
                      f"found {parser.panels}")

    if parser.panel_titles != parser.panels:
        errors.append(f"{path}: every t2-panel needs a t2-panel__title")

    if parser.state_variants == 0:
        errors.append(f"{path}: no t2-state badge with a state variant")

    if parser.inline_code:
        errors.append(f"{path}: inline <style> or <script> is not allowed")

    if parser.external_assets:
        errors.append(
            f"{path}: external assets are not allowed: "
            f"{', '.join(parser.external_assets)}"
        )

    if "TODO" in text or "TBD" in text:
        errors.append(f"{path}: contains a TODO or TBD placeholder")

    return errors


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip())
        return 2

    failed = False
    for name in argv[1:]:
        path = Path(name)
        problems = check(path)
        if problems:
            failed = True
            for problem in problems:
                print(problem, file=sys.stderr)
        else:
            print(f"OK {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
