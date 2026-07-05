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
    summary_match = re.search(r"Summary:\s*(.+)", content)
    ingredients_match = re.search(r"Ingredients:\s*(.+)", content)
    summary = summary_match.group(1).strip() if summary_match else ""
    ingredients = ingredients_match.group(1).strip() if ingredients_match else ""

    return {"title": title, "date": date_added, "file": md_file.name, "summary": summary, "ingredients": ingredients}

def parse_weekly_menu(menu_file_path: Path):
    if not menu_file_path.exists():
        return "Weekly menu not available", ""

    content = menu_file_path.read_text()
    menu_rows_html = []
    today_summary = ""
    
    # Basic Markdown table parser
    lines = content.split('\n')
    header_line = ""
    divider_line = ""
    menu_data_lines = []

    for line in lines:
        if line.strip().startswith('|') and not header_line:
            header_line = line
        elif line.strip().startswith('|') and line.replace('-', '').strip() == '|':
            divider_line = line
        elif line.strip().startswith('|') and header_line and divider_line:
            menu_data_lines.append(line)

    today = datetime.now().strftime('%A') # e.g., Monday

    for i, line in enumerate(menu_data_lines):
        cells = [c.strip() for c in line.split('|') if c.strip()]
        if not cells: continue

        day = cells[0].replace('**', '').strip() # Remove markdown bolding
        meal = cells[1].strip() if len(cells) > 1 else ""

        row_class = "today" if day == today else ""
        row_html = f'<tr class="{row_class}">'
        for cell in cells:
            row_html += f'<td>{cell}</td>'
        row_html += '</tr>'
        menu_rows_html.append(row_html)

        if day == today and not today_summary:
            today_summary = f"Today · {today[:3]}: {meal}"

    return today_summary or "Weekly menu not set", '\n'.join(menu_rows_html)

def generate_library_html():
    # Add support for dynamically loading CSS variables for new categories if needed
    # Currently, relying on style.css to define them, so no action needed here.

    weekly_menu_summary, weekly_menu_rows_html = parse_weekly_menu(Path("/Users/djstd/.openclaw/workspace/weekly_menu.md"))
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
                <a href="recipes/{folder_name}/{recipe["file"]}" class="card-link">
                    <div class="card" style="--ac: var({cat_info["color_var"]});">
                        <h3 data-summary="{recipe["summary"]}" data-ingredients="{recipe["ingredients"]}">{recipe["title"]}</h3>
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
    template_html = template_html.replace('<!-- WEEKLY MENU ITEMS WILL BE INJECTED HERE BY SCRIPT -->', weekly_menu_rows_html)
    template_html = template_html.replace('<!-- TODAY_SUMMARY_PLACEHOLDER -->', weekly_menu_summary)

    OUTPUT_FILE.write_text(template_html)
    print(f"✅ Generated library-view.html with {total_recipes} recipes")

if __name__ == "__main__":
    generate_library_html()
