"""Source-only regression checks for the role-neutral Hidden Oasis launcher.

Run with: python3 deployment/launcher/test_launcher.py

No live requests, credentials or application data are used. Browser layout
is certified separately, before a manual launcher rollout.
"""
from html.parser import HTMLParser
from pathlib import Path
import unittest


HTML = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
EXPECTED = [
    ("operations", "https://operations.hiddenoasis.app", "Operations"),
    ("pos", "https://pos.hiddenoasis.app", "POS"),
    ("inventory", "https://inventory.hiddenoasis.app", "Inventory"),
    ("accounting", "https://accounting.hiddenoasis.app", "Accounting"),
    ("staff", "https://staff.hiddenoasis.app", "Staff & Payroll"),
]


class LauncherParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.tags = []
        self.attrs = []
        self.current = None
        self.in_label = False
        self.footer = ""
        self.in_footer = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        self.tags.append(tag)
        self.attrs.append((tag, data))
        if tag == "a":
            self.current = [data, ""]
            self.links.append(self.current)
        elif tag == "strong":
            self.in_label = True
        elif tag == "footer":
            self.in_footer = True

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None
        elif tag == "strong":
            self.in_label = False
        elif tag == "footer":
            self.in_footer = False

    def handle_data(self, data):
        if self.in_label and self.current is not None:
            self.current[1] += data
        if self.in_footer:
            self.footer += data


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.parser = LauncherParser()
        self.parser.feed(HTML)

    def test_exact_direct_destinations_and_order(self):
        actual = [
            (attrs.get("class"), attrs.get("href"), label.strip())
            for attrs, label in self.parser.links
        ]
        self.assertEqual(actual, EXPECTED)
        self.assertEqual(len({attrs["href"] for attrs, _ in self.parser.links}), 5)

    def test_role_neutral_no_auth_or_credential_controls(self):
        forbidden = {"script", "form", "input", "iframe", "object", "embed",
                     "base", "link", "img", "video", "audio", "source"}
        self.assertFalse(forbidden & set(self.parser.tags))
        for tag, attrs in self.parser.attrs:
            self.assertFalse(any(k.lower().startswith("on") for k in attrs))
            self.assertNotIn("src", attrs)
            self.assertNotIn("srcset", attrs)
            self.assertNotIn("target", attrs)
            self.assertNotIn("tabindex", attrs)
            if tag == "meta":
                self.assertNotIn("http-equiv", attrs)
        self.assertNotRegex(HTML, r"(?i)@import|url\s*\(")
        self.assertIn("sign in with your assigned account", HTML)

    def test_primary_dashboard_keyboard_and_motion(self):
        self.assertRegex(HTML, r"(?s)\.operations\s*\{\s*grid-column:\s*1\s*/\s*-1")
        self.assertRegex(HTML, r"(?s)a:focus-visible\s*\{[^}]+outline:\s*3px solid")
        self.assertIn("prefers-reduced-motion: reduce", HTML)
        self.assertIn("transition: none", HTML)
        self.assertIn('aria-label="Hidden Oasis applications"', HTML)
        self.assertEqual(HTML.count('class="arrow" aria-hidden="true"'), 5)

    def test_responsive_grids_and_familiar_brand(self):
        self.assertIn("repeat(4, minmax(0, 1fr))", HTML)
        self.assertIn("@media (max-width: 900px)", HTML)
        self.assertIn("repeat(2, minmax(0, 1fr))", HTML)
        self.assertIn("@media (max-width: 560px)", HTML)
        self.assertIn("grid-template-columns: 1fr", HTML)
        self.assertIn("<h1>Hidden Oasis</h1>", HTML)
        self.assertEqual(self.parser.footer.strip(), "Hidden Oasis Systems · by C.M.")
        for name, _, _ in EXPECTED:
            self.assertRegex(HTML, rf"\.{name}\s*\{{\s*--accent:")


if __name__ == "__main__":
    unittest.main()
