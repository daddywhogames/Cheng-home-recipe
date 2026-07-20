import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from menu_validator import validate_document


class MenuValidatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("main", "veg", "side"):
            path = self.root / "recipes" / "fish" / f"{name}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# {name}\n\n## Ingredients\n- item\n\n## Method\n1. Cook.\n")

    def tearDown(self):
        self.temp.cleanup()

    def menu(self, *, bad_bento=False, bad_new=False, bad_side=False):
        base = "https://daddywhogames.github.io/Cheng-home-recipe/recipes/fish/"
        lines = [
            "### Weekly Menu for Week of 20 July 2026", "",
            "| Day | Meal | Main protein | Vegetable/fiber | Carbohydrate | Side dish | Recipe source | Packing notes | Status |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
            for meal in ("Lunch", "Dinner"):
                new = meal == "Dinner" and day in ("Tuesday", "Friday")
                if bad_new and day == "Tuesday" and meal == "Dinner":
                    new = False
                status = "NEW DISH — NOT YET APPROVED" if new else "APPROVED LIBRARY RECIPE"
                source = "[New](https://example.com/new-recipe)" if new else f"[Main]({base}main.html)"
                side = f"[Side]({base}side.html)"
                if bad_side and day == "Monday" and meal == "Dinner":
                    side = "Plain cucumber"
                packing = "Bento-ready" if meal == "Lunch" and day in ("Monday", "Wednesday", "Thursday", "Friday") else "Not required"
                if bad_bento and day == "Monday" and meal == "Lunch":
                    packing = "Chilled"
                lines.append(
                    f"| {day} | {meal} | [Main]({base}main.html) | [Veg]({base}veg.html) | Rice | {side} | {source} | {packing} | {status} |"
                )
        path = self.root / "menu.md"
        path.write_text("\n".join(lines) + "\n")
        return path

    def test_valid_menu(self):
        _, report = validate_document(self.menu(), self.root)
        self.assertTrue(report["valid"], report["errors"])

    def test_bento_gate(self):
        _, report = validate_document(self.menu(bad_bento=True), self.root)
        self.assertFalse(report["valid"])
        self.assertTrue(any("bento" in item.lower() for item in report["errors"]))

    def test_new_dish_gate(self):
        _, report = validate_document(self.menu(bad_new=True), self.root)
        self.assertFalse(report["valid"])

    def test_proposed_side_gate(self):
        _, report = validate_document(self.menu(bad_side=True), self.root)
        self.assertFalse(report["valid"])
        self.assertTrue(any("proposed side" in item.lower() for item in report["errors"]))

    def test_unverified_library_file_is_rejected(self):
        (self.root / "recipes/fish/main.md").write_text(
            "# Main\n\n⚠️ Cookbook-only technique; verify against source.\n"
        )
        _, report = validate_document(self.menu(), self.root)
        self.assertFalse(report["valid"])
        self.assertTrue(any("not fully verified" in item.lower() for item in report["errors"]))

    @patch("menu_validator.check_http", return_value="HTTP 403")
    def test_unreachable_new_dish_source_is_rejected(self, _check):
        _, report = validate_document(self.menu(), self.root, check_links=True)
        self.assertFalse(report["valid"])
        self.assertTrue(any("source url failed" in item.lower() for item in report["errors"]))

    def test_private_external_source_is_rejected(self):
        path = self.menu()
        path.write_text(path.read_text().replace(
            "https://example.com/new-recipe", "https://127.0.0.1/new-recipe"
        ))
        _, report = validate_document(path, self.root)
        self.assertFalse(report["valid"])
        self.assertTrue(any("unsafe external" in item.lower() for item in report["errors"]))


if __name__ == "__main__":
    unittest.main()
