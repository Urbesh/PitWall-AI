"""Check that the distributed lessons stay connected to the project."""
import re
import unittest

import nbformat

from pitwall.paths import ROOT


class DocumentationTests(unittest.TestCase):
    def check_links(self, page, text):
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if link.startswith(("https://", "http://", "#")):
                continue
            dest = (page.parent / link.split("#")[0]).resolve()
            with self.subTest(page=page.name, link=link):
                self.assertTrue(dest.is_relative_to(ROOT))
                self.assertTrue(dest.exists(), link)
                # Windows filesystems can mask case mistakes in GitHub links.
                parent = ROOT
                for item in dest.relative_to(ROOT).parts:
                    self.assertIn(item, [p.name for p in parent.iterdir()])
                    parent = parent / item

    def test_guides(self):
        for path in [ROOT / "README.md", *(ROOT / "docs").glob("*.md"),
                     ROOT / "notebooks" / "README.md"]:
            self.check_links(path, path.read_text(encoding="utf-8-sig"))

    def test_lesson_collection(self):
        folder = ROOT / "notebooks"
        books = sorted(folder.glob("*.ipynb"))
        self.assertEqual([int(p.name[:2]) for p in books], list(range(1, 31)))
        index = (folder / "README.md").read_text(encoding="utf-8-sig")
        for book in books:
            self.assertIn(f"]({book.name})", index)
            doc = nbformat.read(book, as_version=4)
            nbformat.validate(doc)
            self.assertTrue(any(c.get("outputs") for c in doc.cells), book.name)
            for cell in doc.cells:
                if cell.cell_type == "markdown":
                    self.check_links(book, cell.source)
                elif cell.cell_type == "code":
                    self.assertFalse(any(o.output_type == "error" for o in cell.outputs))
