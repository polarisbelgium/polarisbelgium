import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.assets = []
        self.inline = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag in ("script", "link"):
            self.assets.append(attrs.get("src") or attrs.get("href"))
        if "style" in attrs or any(name.startswith("on") for name in attrs):
            self.inline.append(tag)


class FrontendContract(unittest.TestCase):
    def test_static_assets_and_secure_rendering_contract(self):
        page = Page()
        page.feed((ROOT / "index.html").read_text())
        js = (ROOT / "app.js").read_text()
        self.assertEqual(len(page.ids), len(set(page.ids)))
        self.assertLessEqual(set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', js)), set(page.ids))
        self.assertTrue(all(path and (ROOT / path).is_file() for path in page.assets))
        self.assertFalse(page.inline)
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("localStorage", js)
        self.assertIn('textContent', js)


if __name__ == "__main__":
    unittest.main()
