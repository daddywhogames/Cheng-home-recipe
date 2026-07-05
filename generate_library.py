#!/usr/bin/env python3
from pathlib import Path
from datetime import datetime
import re

RECIPES_DIR = Path("/Users/djstd/.openclaw/workspace/recipes")
OUTPUT_FILE = Path("/Users/djstd/.openclaw/workspace/library-view.html")
CATEGORIES = {
    "chicken": {"label": "🍗 Chicken", "color_var": "--chicken"},
    "fish": {"label": "🐟 Fish & Seafood", "color_var": "--fish"},
    "mains": {"label": "🍽️ Mains", "color_var": "--mains"},
    "sides": {"label": "🥗 Sides", "color_var": "--sides"},
    "inbox": {"label": "📥 Inbox", "color_var": "--inbox"},
    "library": {"label": "📚 Library", "color_var": "--library"},
}

def get_recipe_info(md_file: Path):
    content = md_file.read_text()
    title_match = re.search(r"^#\s+(.+)$", content, re.M)
    date_match = re.search(r"Date Added:\s*(\d{4}-\d{2}-\d{2})", content)

    title = title_match.group(1).strip() if title_match else md_file.stem.replace('-', ' ').replace('_', ' ').title()
    date_added = date_match.group(1) if date_match else "unknown"

    return {"title": title, "date": date_added, "file": md_file.name}

def generate_library_html():
    template_html = Path("/Users/djstd/.openclaw/workspace/templates/library-view-template.html").read_text() # Read a clean template

    all_cards_html = []
    total_recipes = 0
    category_stats = {}

    for folder_name, cat_info in CATEGORIES.items():
        folder_path = RECIPES_DIR / folder_name
        if not folder_path.exists():
            continue

        recipes_in_category = sorted(
            [get_recipe_info(f) for f in folder_path.glob("*.md")],
            key=lambda x: x["title"]
        )
        category_stats[folder_name] = len(recipes_in_category)
        total_recipes += len(recipes_in_category)

        if recipes_in_category:
            category_cards_html = []
            for recipe in recipes_in_category:
                card_html = f'''
                <a href="{folder_name}/{recipe["file"]}" class="card-link">
                    <div class="card" style="--ac: var({cat_info["color_var"]});">
                        <h3>{recipe["title"]}</h3>
                        <div class="meta">Added: {recipe["date"]}</div>
                    </div>
                </a>
                '''
                category_cards_html.append(card_html)

            section_html = f'''
            <div class="section">
                <div class="sec-head">
                    <div class="dot" style="background:var({cat_info["color_var"]});"></div>
                    {cat_info["label"]} ({len(recipes_in_category)})
                </div>
                <div class="grid">
                    {"".join(category_cards_html)}
                </div>
            </div>
            '''
            all_cards_html.append(section_html)

    # Generate recipe counts and stats bar
    stats_bar_parts = []
    for folder_name, cat_info in CATEGORIES.items():
        count = category_stats.get(folder_name, 0)
        stats_bar_parts.append(f'''<div class="stat"><div class="n" style="color:var({cat_info["color_var"]})">{count}</div><div class="l">{cat_info["label"].split(' ')[-1]}</div></div>''')
    recipe_counts_html = ''.join(stats_bar_parts) + f' <span class="total-recipes">Total: {total_recipes}</span>'

    # Update header with last updated time and recipe counts
    updated_datetime = datetime.now().strftime('%Y-%m-%d')
    updated_text = datetime.now().strftime('%d %b %Y')
    template_html = template_html.replace('[LAST_UPDATED_DATETIME]', updated_datetime)
    template_html = template_html.replace('[LAST_UPDATED_TEXT]', updated_text)
    template_html = template_html.replace('<!-- RECIPE_COUNTS_PLACEHOLDER -->', recipe_counts_html)

    # Inject recipe sections
    template_html = template_html.replace('<!-- RECIPE_SECTIONS_INJECTED_HERE -->', ''.join(all_cards_html))

    OUTPUT_FILE.write_text(template_html)
    print(f"✅ Generated library-view.html with {total_recipes} recipes")

if __name__ == "__main__":
    generate_library_html()
