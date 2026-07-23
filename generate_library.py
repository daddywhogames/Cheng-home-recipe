#!/usr/bin/env python3
"""Safely update the approved weekly menu in the existing Cheng's Kitchen page.

This intentionally preserves the recipe-library markup and styling byte-for-byte.
Use --preview for review. Use --write only after the approved diff is reviewed.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from menu_validator import HEADERS as MODERN_HEADERS
from menu_validator import validate_document


ROOT = Path(__file__).resolve().parent
MENU_FILE = ROOT / "weekly_menu.md"
LIVE_PAGE = ROOT / "recipes" / "library-view.html"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
MEALS = ("Lunch", "Dinner")

DETAILS_RE = re.compile(
    r'^[ \t]*<details\s+id=["\']weekly-menu["\'][^>]*>.*?</details>',
    re.IGNORECASE | re.DOTALL | re.MULTILINE,
)
TIME_RE = re.compile(
    r'<time\s+datetime=["\'][^"\']*["\']>(?:Last updated|Most recent update):\s*.*?</time>',
    re.IGNORECASE | re.DOTALL,
)
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


class MenuError(ValueError):
    """Raised when the approved menu cannot be validated safely."""


def clean_markdown(value: str) -> str:
    return value.replace("**", "").strip()


def inline_html(value: str) -> str:
    """Escape text and retain only safe http(s) Markdown links."""
    value = clean_markdown(value)
    pieces: list[str] = []
    cursor = 0
    for match in LINK_RE.finditer(value):
        pieces.append(html.escape(value[cursor : match.start()]))
        label, url = match.groups()
        parsed = urlparse(url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise MenuError(f"Unsafe or invalid recipe URL: {url}")
        pieces.append(
            f'<a href="{html.escape(url.strip(), quote=True)}">'
            f"{html.escape(label.strip())}</a>"
        )
        cursor = match.end()
    pieces.append(html.escape(value[cursor:]))
    return "".join(pieces)


def parse_menu(path: Path) -> tuple[str, list[dict[str, str]]]:
    if not path.is_file():
        raise MenuError(f"Menu file not found: {path}")

    text = path.read_text(encoding="utf-8")
    heading = re.search(
        r"^###\s+Weekly Menu(?:\s+for Week of\s+(.+?)|\s*\(([^)]+)\))\s*$",
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    if not heading:
        raise MenuError("Expected a dated Weekly Menu heading")
    week_label = next(group for group in heading.groups() if group).strip()

    table_lines = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    if len(table_lines) < 3:
        raise MenuError("Weekly menu Markdown table is missing")

    headers = [clean_markdown(cell) for cell in table_lines[0].strip("|").split("|")]
    modern = list(MODERN_HEADERS)
    if headers == modern:
        document, report = validate_document(path, ROOT, check_links=False)
        if not report["valid"]:
            raise MenuError("Modern menu validation failed: " + "; ".join(report["errors"]))
        return document.week_label, [
            {
                "day": clean_markdown(row["Day"]),
                "meal": clean_markdown(row["Meal"]).title(),
                "protein": row["Main protein"],
                "vegetable": row["Vegetable/fiber"],
                "side": row["Side dish"],
                "carbohydrate": row["Carbohydrate"],
                "source": row["Recipe source"],
                "status": row["Status"],
            }
            for row in document.rows
        ]

    expected = ["Day", "Meal", "Protein", "Fibre Vegetable", "Side Dish", "Carbohydrate / Soup"]
    if headers != expected:
        raise MenuError(f"Unexpected menu columns: {headers}")

    rows: list[dict[str, str]] = []
    current_day = ""
    for line in table_lines[2:]:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != len(expected):
            raise MenuError(f"Menu row has {len(cells)} cells instead of {len(expected)}: {line}")
        if clean_markdown(cells[0]):
            current_day = clean_markdown(cells[0])
        if current_day not in WEEKDAYS:
            continue
        meal = clean_markdown(cells[1]).title()
        if meal not in MEALS:
            raise MenuError(f"{current_day} has unsupported meal type: {meal}")
        rows.append(
            {
                "day": current_day,
                "meal": meal,
                "protein": cells[2],
                "vegetable": cells[3],
                "side": cells[4],
                "carbohydrate": cells[5],
            }
        )

    expected_pairs = [(day, meal) for day in WEEKDAYS for meal in MEALS]
    actual_pairs = [(row["day"], row["meal"]) for row in rows]
    if actual_pairs != expected_pairs:
        raise MenuError(f"Expected Monday-Friday lunch and dinner in order; found: {actual_pairs}")

    return week_label, rows


def render_details(week_label: str, rows: list[dict[str, str]]) -> str:
    try:
        week_start = datetime.strptime(week_label, "%d %B %Y").strftime("%Y-%m-%d")
    except ValueError as exc:
        raise MenuError(f"Expected week date like '27 July 2026'; found: {week_label}") from exc

    rendered_rows = []
    for row in rows:
        protein = row["protein"]
        source = row.get("source", "")
        primary = protein if LINK_RE.search(protein) else source if LINK_RE.search(source) else protein
        meal_details = (
            f"<strong>{inline_html(primary)}</strong>"
            f'<span class="note">Vegetable/fibre: {inline_html(row["vegetable"])}</span>'
            f'<span class="note">Carbohydrate: {inline_html(row["carbohydrate"])}</span>'
            f'<span class="note">Side: {inline_html(row["side"])}</span>'
        )
        rendered_rows.append(
            f'          <tr data-day="{html.escape(row["day"])}">'
            f'<td>{html.escape(row["day"])} — {html.escape(row["meal"])}</td>'
            f"<td>{meal_details}</td></tr>"
        )

    summary = f"Week of {html.escape(week_label)} — tap to expand"
    return "\n".join(
        [
            f'  <details id="weekly-menu" data-week-start="{week_start}">',
            f'    <summary><span id="menu-summary">{summary}</span></summary>',
            '    <div class="menu-inner">',
            "      <table>",
            "        <thead><tr><th>Day / meal</th><th>Menu</th></tr></thead>",
            "        <tbody>",
            *rendered_rows,
            "        </tbody>",
            "      </table>",
            '      <button id="menu-view-toggle" type="button" hidden>Show full week</button>',
            "    </div>",
            "  </details>",
        ]
    )


def build_page(source: str, week_label: str, rows: list[dict[str, str]]) -> str:
    if len(DETAILS_RE.findall(source)) != 1:
        raise MenuError("Expected exactly one weekly-menu section in the live page")
    result = DETAILS_RE.sub(render_details(week_label, rows), source, count=1)
    updated = datetime.now(ZoneInfo("Asia/Singapore"))
    updated_markup = (
        f'<time datetime="{updated:%Y-%m-%d}">'
        f"Most recent update: {updated.day} {updated:%B %Y}</time>"
    )
    if len(TIME_RE.findall(result)) != 1:
        raise MenuError("Expected exactly one last-updated time in the live page")
    result = TIME_RE.sub(updated_markup, result, count=1)

    if result.count('id="weekly-menu"') != 1:
        raise MenuError("Generated page must contain exactly one weekly-menu section")
    if result.count("<tbody>") < 1 or len(
        re.findall(r'<tr data-day="[^"]+"><td>.*? — (?:Lunch|Dinner)</td>', result)
    ) != 10:
        raise MenuError("Generated page does not contain exactly ten weekday meal rows")
    if "RECIPE_SECTIONS_INJECTED_HERE" in result or "WEEKLY MENU ITEMS WILL BE INJECTED" in result:
        raise MenuError("Unresolved template placeholder detected")
    if "<main id=\"recipe-library\">" not in result:
        raise MenuError("Recipe library content was lost")
    return result


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="validate without writing")
    mode.add_argument("--preview", type=Path, help="write a review preview to this path")
    mode.add_argument("--write", action="store_true", help="atomically update the live repository file")
    args = parser.parse_args()

    week_label, rows = parse_menu(MENU_FILE)
    source = LIVE_PAGE.read_text(encoding="utf-8")
    result = build_page(source, week_label, rows)

    if args.preview:
        atomic_write(args.preview.resolve(), result)
        print(f"PREVIEW: {args.preview.resolve()}")
    elif args.write:
        atomic_write(LIVE_PAGE, result)
        print(f"UPDATED: {LIVE_PAGE}")
    else:
        print(f"VALID: {len(rows)} meals for {week_label}; no files changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
