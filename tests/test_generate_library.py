import tempfile
import unittest
from pathlib import Path

from generate_library import LIVE_PAGE, parse_menu, render_details


class ModernGeneratorCompatibilityTests(unittest.TestCase):
    def test_modern_nine_column_menu_parses(self):
        base = "https://daddywhogames.github.io/Cheng-home-recipe/recipes/"
        main = base + "fish/Mirin%20Salmon%20Rice%20Balls.html"
        side = base + "sides/broccoli-blanched-sesame-oil-justonecookbook.html"
        lines = [
            "### Weekly Menu for Week of 20 July 2026", "",
            "| Day | Meal | Main protein | Vegetable/fiber | Carbohydrate | Side dish | Recipe source | Packing notes | Status |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
            for meal in ("Lunch", "Dinner"):
                new = day in ("Tuesday", "Friday") and meal == "Dinner"
                source = "[New](https://example.com/new)" if new else f"[Main]({main})"
                protein = "New main" if new else f"[Main]({main})"
                status = "NEW DISH — NOT YET APPROVED" if new else "APPROVED LIBRARY RECIPE"
                packing = "Bento-ready" if meal == "Lunch" and day != "Tuesday" else "Not required"
                lines.append(
                    f"| {day} | {meal} | {protein} | [Veg]({side}) | Rice | [Side]({side}) | {source} | {packing} | {status} |"
                )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "weekly_menu.md"
            path.write_text("\n".join(lines) + "\n")
            week, rows = parse_menu(path)
        self.assertEqual("20 July 2026", week)
        self.assertEqual(10, len(rows))
        rendered = render_details(week, rows)
        self.assertIn('<a href="https://example.com/new">New</a>', rendered)
        self.assertEqual(2, rendered.count('href="https://example.com/new"'))
        self.assertIn('data-week-start="2026-07-20"', rendered)
        self.assertEqual(2, rendered.count('data-day="Monday"'))
        self.assertEqual(2, rendered.count('data-day="Friday"'))
        self.assertIn('id="menu-summary"', rendered)
        self.assertIn('id="menu-view-toggle"', rendered)

    def test_published_library_uses_working_recipe_links(self):
        page = LIVE_PAGE.read_text(encoding="utf-8")
        self.assertNotIn('.md"', page)
        self.assertNotIn("chicken/reel-", page)
        self.assertNotIn('class="card-link"', page)
        self.assertNotIn("\\n", page)
        self.assertEqual(1, page.count('<main id="recipe-library">'))
        self.assertEqual(1, page.count("</html>"))
        self.assertIn("timeZone: 'Asia/Singapore'", page)
        self.assertIn("row.hidden = !isToday", page)
        self.assertIn('"Show today\'s menu"', page)
        for reel_id in (
            "DE7JVZPysPm",
            "DT232oHkjB_",
            "DSCv42iD2rJ",
            "DTIm_yuAKMJ",
        ):
            self.assertIn(f"https://www.instagram.com/reel/{reel_id}/", page)


if __name__ == "__main__":
    unittest.main()
