#!/usr/bin/env python3
"""Deterministic validation for Recipe Bot's modern weekly-menu format."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
MEALS = ("Lunch", "Dinner")
HEADERS = (
    "Day", "Meal", "Main protein", "Vegetable/fiber", "Carbohydrate",
    "Side dish", "Recipe source", "Packing notes", "Status",
)
LIBRARY_HOST = "daddywhogames.github.io"
LIBRARY_PREFIX = "/Cheng-home-recipe/recipes/"
LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
DISALLOWED_LIBRARY_MARKERS = (
    "cookbook-only", "captcha-blocked", "verify against source",
)
EMPTY_VALUES = {"", "-", "—", "none", "n/a", "(none)"}


class ValidationFailure(ValueError):
    pass


@dataclass(frozen=True)
class MenuDocument:
    week_label: str
    rows: list[dict[str, str]]


def clean(value: str) -> str:
    return value.replace("**", "").strip()


def links(value: str) -> list[tuple[str, str]]:
    return [(label.strip(), url.strip()) for label, url in LINK_RE.findall(value)]


def _heading(text: str) -> str:
    patterns = (
        r"^###\s+Weekly Menu for Week of\s+(.+?)\s*$",
        r"^###\s+Weekly Menu\s*\((.+?)\)\s*$",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
        if match:
            return match.group(1).strip()
    raise ValidationFailure("Missing dated weekly-menu heading")


def parse_modern_menu(path: Path) -> MenuDocument:
    text = path.read_text(encoding="utf-8")
    table = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    if len(table) < 3:
        raise ValidationFailure("Weekly menu Markdown table is missing")
    headers = tuple(clean(cell) for cell in table[0].strip("|").split("|"))
    if headers != HEADERS:
        raise ValidationFailure(f"Expected modern columns {HEADERS}; found {headers}")

    rows: list[dict[str, str]] = []
    for line in table[2:]:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != len(HEADERS):
            raise ValidationFailure(f"Row has {len(cells)} cells, expected {len(HEADERS)}: {line}")
        rows.append(dict(zip(HEADERS, cells)))
    return MenuDocument(_heading(text), rows)


def library_path(repo_root: Path, url: str) -> Path | None:
    parsed = urlparse(url)
    if parsed.netloc.lower() != LIBRARY_HOST or not parsed.path.startswith(LIBRARY_PREFIX):
        return None
    relative = unquote(parsed.path[len("/Cheng-home-recipe/"):])
    if relative.endswith(".html"):
        relative = relative[:-5] + ".md"
    candidate = (repo_root / relative).resolve()
    recipes_root = (repo_root / "recipes").resolve()
    if candidate != recipes_root and recipes_root not in candidate.parents:
        raise ValidationFailure(f"Library URL escapes recipes directory: {url}")
    return candidate


def check_http(url: str, timeout: float = 12.0) -> str | None:
    safety_problem = external_url_safety_problem(url)
    if safety_problem:
        return safety_problem
    request = Request(url, headers={"User-Agent": "Cheng-Recipe-Validator/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if 200 <= response.status < 400:
                return None
            return f"HTTP {response.status}"
    except HTTPError as exc:
        return f"HTTP {exc.code}"
    except (URLError, TimeoutError, OSError) as exc:
        return type(exc).__name__


def external_url_safety_problem(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return "external sources must use HTTPS"
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        return "credentials and custom ports are forbidden"
    hostname = parsed.hostname.lower().rstrip(".")
    if hostname == "localhost" or hostname.endswith((".localhost", ".local")):
        return "local addresses are forbidden"
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return None
    return None if address.is_global else "private or non-global addresses are forbidden"


def validate_document(
    menu_path: Path,
    repo_root: Path,
    *,
    check_links: bool = False,
) -> tuple[MenuDocument, dict[str, object]]:
    repo_root = repo_root.resolve()
    menu_path = menu_path.resolve()
    document = parse_modern_menu(menu_path)
    errors: list[str] = []
    warnings: list[str] = []
    opened_files: set[str] = set()
    checked_urls: set[str] = set()

    expected_pairs = [(day, meal) for day in WEEKDAYS for meal in MEALS]
    actual_pairs = [(clean(row["Day"]), clean(row["Meal"]).title()) for row in document.rows]
    if actual_pairs != expected_pairs:
        errors.append(f"Expected exactly Monday-Friday lunch/dinner in order; found {actual_pairs}")

    new_pairs: list[tuple[str, str]] = []
    required_bento = {("Monday", "Lunch"), ("Wednesday", "Lunch"),
                      ("Thursday", "Lunch"), ("Friday", "Lunch")}

    for index, row in enumerate(document.rows, start=1):
        day, meal = clean(row["Day"]), clean(row["Meal"]).title()
        label = f"row {index} ({day} {meal})"
        for field in ("Main protein", "Vegetable/fiber", "Carbohydrate", "Side dish"):
            if clean(row[field]).lower() in EMPTY_VALUES:
                errors.append(f"{label}: {field} is empty")

        status = clean(row["Status"])
        is_new = status == "NEW DISH — NOT YET APPROVED"
        if is_new:
            new_pairs.append((day, meal))
        elif status != "APPROVED LIBRARY RECIPE":
            errors.append(f"{label}: invalid status {status!r}")

        if (day, meal) in required_bento:
            note = clean(row["Packing notes"]).lower()
            if not any(word in note for word in ("bento", "packable", "pack-ready")):
                errors.append(f"{label}: required lunch is not explicitly bento-packable")

        side_links = links(row["Side dish"])
        if not side_links and "PROPOSED SIDE, NOT YET APPROVED" not in row["Side dish"].upper():
            errors.append(f"{label}: unlinked side must be labeled PROPOSED SIDE, NOT YET APPROVED")

        source_links = links(row["Recipe source"])
        if len(source_links) != 1:
            errors.append(f"{label}: Recipe source must contain exactly one HTTPS Markdown link")
            continue
        source_url = source_links[0][1]
        source_local = library_path(repo_root, source_url)
        if is_new and source_local is not None:
            errors.append(f"{label}: new dish source is already in the approved library")
        if is_new and source_local is None:
            safety_problem = external_url_safety_problem(source_url)
            if safety_problem:
                errors.append(f"{label}: unsafe external source ({safety_problem})")
            else:
                existing = [
                    str(path.relative_to(repo_root))
                    for path in (repo_root / "recipes").rglob("*.md")
                    if source_url in path.read_text(encoding="utf-8")
                ]
                if existing:
                    errors.append(f"{label}: new-dish source already exists in library files {existing}")
        if not is_new and source_local is None:
            errors.append(f"{label}: approved library recipe must link to the Cheng library")

        row_links: set[str] = {url for field in (
            "Main protein", "Vegetable/fiber", "Side dish", "Recipe source"
        ) for _, url in links(row[field])}
        for url in row_links:
            local = library_path(repo_root, url)
            if local is not None:
                if not local.is_file():
                    errors.append(f"{label}: library link has no local recipe file: {url}")
                    continue
                relative = str(local.relative_to(repo_root))
                opened_files.add(relative)
                content = local.read_text(encoding="utf-8").lower()
                marker = next((item for item in DISALLOWED_LIBRARY_MARKERS if item in content), None)
                if marker:
                    errors.append(f"{label}: {relative} is not fully verified ({marker})")
                if "quantities not fully captured" in content:
                    if "verify quantities" not in clean(row["Packing notes"]).lower():
                        errors.append(f"{label}: incomplete quantities require 'Verify quantities' note")
                    else:
                        warnings.append(f"{label}: quantities require confirmation before cooking")
            elif check_links:
                checked_urls.add(url)
                problem = check_http(url)
                if problem:
                    errors.append(f"{label}: source URL failed verification ({problem}): {url}")

    if new_pairs != [("Tuesday", "Dinner"), ("Friday", "Dinner")]:
        errors.append(f"New dishes must be Tuesday and Friday dinner only; found {new_pairs}")

    report: dict[str, object] = {
        "valid": not errors,
        "week": document.week_label,
        "meal_count": len(document.rows),
        "opened_library_files": sorted(opened_files),
        "checked_external_urls": sorted(checked_urls),
        "warnings": warnings,
        "errors": errors,
    }
    return document, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("menu", nargs="?", type=Path, default=Path("weekly_menu.md"))
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--check-links", action="store_true", help="require HTTP 2xx/3xx for external sources")
    parser.add_argument("--json", action="store_true", help="print machine-readable evidence")
    args = parser.parse_args()
    try:
        _, report = validate_document(args.menu.resolve(), args.repo_root.resolve(), check_links=args.check_links)
    except (OSError, ValidationFailure) as exc:
        report = {"valid": False, "errors": [str(exc)]}
    print(json.dumps(report, indent=2, sort_keys=True) if args.json else _human(report))
    return 0 if report.get("valid") else 1


def _human(report: dict[str, object]) -> str:
    lines = ["VALID" if report.get("valid") else "INVALID"]
    lines.extend(f"WARNING: {item}" for item in report.get("warnings", []))
    lines.extend(f"ERROR: {item}" for item in report.get("errors", []))
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
