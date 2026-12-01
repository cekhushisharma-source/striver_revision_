#!/usr/bin/env python3
"""Build a2z.json from the official takeUforward A2Z sheet payload.

The sheet page is a Next.js app. Its server-rendered RSC payload contains the
complete syllabus as JSON, so we extract that instead of scraping the table.

Usage:
    python3 scripts/update_content.py
"""

from __future__ import annotations

import collections
import json
import re
import sys
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD_DATA = ROOT / "a2z.json"
NEW_DATA = ROOT / "a2z.json"
FALLBACK_JS = ROOT / "a2z-data.js"
SHEET_URL = "https://takeuforward.org/prep-hub/strivers-a2z-dsa-sheet"
SHEET_SLUG = "strivers-a2z-dsa-sheet"


def fetch_html() -> str:
    request = urllib.request.Request(
        SHEET_URL,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def extract_syllabus(html: str) -> tuple[list[list[str]], list[list], list[int]]:
    match = re.search(r"self\.__next_f\.push\((\[1,.*?\])\)</script>", html, re.S)
    if not match:
        raise RuntimeError("Could not find the Next.js RSC payload")

    payload = json.loads(match.group(1))[1]
    marker = '30:["$","$L71",null,'
    start = payload.find(marker)
    if start == -1:
        raise RuntimeError("Could not find the sheet data in the RSC payload")

    obj, _ = json.JSONDecoder().raw_decode(payload[start + len("30:") :])
    sheet = obj[3]["data"]["sheet"]
    syllabus = sheet["sheet_syllabus"]
    return syllabus["fields"], syllabus["rows"], syllabus["roots"]


def normalize_title(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def plus_slug(url: str | None) -> str | None:
    if not url:
        return None
    match = re.search(r"/plus/dsa/problems/([^/?#]+)", url)
    return match.group(1) if match else None


def leetcode_slug(url: str | None) -> str | None:
    if not url:
        return None
    match = re.search(r"leetcode\.com/problems/([^/?#]+)", url)
    return match.group(1) if match else None


def youtube_key(url: str | None) -> str | None:
    if not url:
        return None
    match = re.search(r"(?:youtu\.be/|v=)([A-Za-z0-9_-]{6,})", url)
    return match.group(1) if match else None


def resolve_reference(value, rows: list[list], depth: int = 0):
    """Resolve duplicated RSC fields such as ``$30:...:rows:17:16``."""
    seen = set()
    while (
        isinstance(value, str)
        and value.startswith("$30:props:data:sheet:sheet_syllabus:rows:")
        and value not in seen
        and depth < 10
    ):
        seen.add(value)
        parts = value.split(":")
        row_index, field_index = int(parts[-2]), int(parts[-1])
        value = rows[row_index][field_index]
        depth += 1
    return value


def build(html: str) -> list[dict]:
    fields, rows, roots = extract_syllabus(html)
    objects = []
    for index, row in enumerate(rows):
        obj = dict(zip(fields[row[0]], row[1:]))
        obj["_index"] = index
        objects.append(obj)

    old_data = json.loads(OLD_DATA.read_text(encoding="utf-8"))
    old_topics = [
        topic
        for step in old_data
        for sub_step in step.get("sub_steps", [])
        for topic in sub_step.get("topics", [])
    ]

    old_by_plus = collections.defaultdict(list)
    old_by_leetcode = collections.defaultdict(list)
    old_by_title = collections.defaultdict(list)
    old_by_youtube = collections.defaultdict(list)
    for topic in old_topics:
        slug = plus_slug(topic.get("plus_link"))
        if slug:
            old_by_plus[slug].append(topic)
        slug = leetcode_slug(topic.get("lc_link"))
        if slug:
            old_by_leetcode[slug].append(topic)
        old_by_title[normalize_title(topic.get("question_title"))].append(topic)
        key = youtube_key(topic.get("yt_link"))
        if key:
            old_by_youtube[key].append(topic)

    def find_old_topic(item: dict):
        # The most reliable match is the same takeUforward problem slug.
        slug = item.get("slug")
        if slug and slug in old_by_plus:
            candidates = old_by_plus[slug]
            if len(candidates) == 1:
                return candidates[0], "slug"
            for candidate in candidates:
                if normalize_title(candidate.get("question_title")) == normalize_title(item.get("label")):
                    return candidate, "slug-title"

        slug = leetcode_slug(item.get("leetcode_link"))
        if slug and slug in old_by_leetcode:
            candidates = old_by_leetcode[slug]
            if len(candidates) == 1:
                return candidates[0], "leetcode"
            for candidate in candidates:
                if normalize_title(candidate.get("question_title")) == normalize_title(item.get("label")):
                    return candidate, "leetcode-title"

        candidates = old_by_title.get(normalize_title(item.get("label")), [])
        if len(candidates) == 1:
            return candidates[0], "title"

        key = youtube_key(item.get("yt_video"))
        if key and key in old_by_youtube and len(old_by_youtube[key]) == 1:
            candidate = old_by_youtube[key][0]
            similarity = SequenceMatcher(
                None,
                normalize_title(item.get("label")),
                normalize_title(candidate.get("question_title")),
            ).ratio()
            if similarity >= 0.55:
                return candidate, "youtube"

        return None, None

    used_old_ids: set[str] = set()
    used_ids: set[str] = set()
    matched: dict[int, dict] = {}
    matched_methods: collections.Counter[str] = collections.Counter()

    def assign_id(item: dict) -> str:
        old_topic, method = find_old_topic(item)
        if old_topic and old_topic["id"] not in used_old_ids:
            used_old_ids.add(old_topic["id"])
            used_ids.add(old_topic["id"])
            matched[item["_index"]] = old_topic
            matched_methods[method] += 1
            return old_topic["id"]

        base = (item.get("slug") or f"item-{item.get('id')}").strip().lower()
        base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-") or f"item-{item.get('id')}"
        candidate = base
        if candidate in used_ids:
            candidate = f"{base}-{item.get('id')}"
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base}-{item.get('id')}-{suffix}"
            suffix += 1
        used_ids.add(candidate)
        return candidate

    def collect_items(category_index: int, seen: set[int]) -> list[dict]:
        collected = []
        for child_index in rows[category_index][5]:
            child_type = rows[child_index][3]
            if child_type == "category":
                collected.extend(collect_items(child_index, seen))
            elif child_type == "item" and child_index not in seen:
                seen.add(child_index)
                collected.append(objects[child_index])
            # Contest rows are links to contests, not individual questions.
        return collected

    new_data: list[dict] = []
    seen_items: set[int] = set()

    for step_number, root_index in enumerate(roots, start=1):
        root = objects[root_index]
        step = {
            "step_no": step_number,
            "step_title": root["label"].strip(),
            "sub_steps": [],
        }
        sub_step_number = 0

        for child_index in root["children"]:
            child = objects[child_index]
            if child["type"] != "category":
                continue

            items = collect_items(child_index, seen_items)
            if not items:
                continue

            sub_step_number += 1
            sub_step = {
                "sub_step_no": sub_step_number,
                "sub_step_title": child["label"].strip(),
                "topics": [],
            }

            for serial_number, item in enumerate(items, start=1):
                topic_id = assign_id(item)
                old_topic = matched.get(item["_index"])
                layout_type = item.get("layoutType")

                post_link = item.get("free_blog_link")
                if post_link and post_link.startswith("/"):
                    post_link = "https://takeuforward.org" + post_link

                if layout_type == "learning":
                    tuf_link = f"https://takeuforward.org/learning/dsa/{item['slug']}?source={SHEET_SLUG}"
                elif layout_type == "practice":
                    tuf_link = f"https://takeuforward.org/practice/dsa/{item['slug']}?source={SHEET_SLUG}"
                else:
                    tuf_link = None

                tags = []
                for key in ("topic_tags", "pattern_tags"):
                    resolved = resolve_reference(item.get(key), rows)
                    if isinstance(resolved, list):
                        for tag in resolved:
                            if isinstance(tag, dict):
                                tags.append(
                                    {
                                        "value": tag.get("slug") or tag.get("id"),
                                        "label": tag.get("name") or tag.get("slug"),
                                    }
                                )

                difficulty = None
                if old_topic and old_topic.get("difficulty") is not None:
                    difficulty = old_topic["difficulty"]
                if difficulty is None:
                    difficulty = {"basic": 0, "core": 1, "pro": 2}.get(
                        item.get("difficulty"),
                        0 if layout_type == "learning" else 1,
                    )

                topic = {
                    "id": topic_id,
                    "step_no": step_number,
                    "sub_step_no": sub_step_number,
                    "sl_no": serial_number,
                    "step_title": step["step_title"],
                    "sub_step_title": sub_step["sub_step_title"],
                    "question_title": item["label"].strip(),
                    "post_link": post_link
                    or (old_topic.get("post_link") if old_topic else None),
                    "yt_link": item.get("yt_video")
                    or (old_topic.get("yt_link") if old_topic else None),
                    "plus_link": tuf_link
                    or (old_topic.get("plus_link") if old_topic else None),
                    "editorial_link": (
                        (old_topic.get("editorial_link") if old_topic else None)
                        or (f"{tuf_link}&tab=editorial" if tuf_link else None)
                    ),
                    "gfg_link": old_topic.get("gfg_link") if old_topic else None,
                    "cs_link": old_topic.get("cs_link") if old_topic else None,
                    "lc_link": item.get("leetcode_link")
                    or (old_topic.get("lc_link") if old_topic else None),
                    "company_tags": old_topic.get("company_tags") if old_topic else None,
                    "difficulty": difficulty,
                    "ques_topic": json.dumps(tags)
                    if tags
                    else (old_topic.get("ques_topic") if old_topic else None),
                    "slug": item.get("slug"),
                    "layout_type": layout_type,
                    "duration": item.get("duration"),
                }
                sub_step["topics"].append(topic)

            step["sub_steps"].append(sub_step)

        new_data.append(step)

    total_topics = sum(
        len(sub_step["topics"]) for step in new_data for sub_step in step["sub_steps"]
    )
    if len(seen_items) != total_topics:
        raise RuntimeError("Some items were visited more than once")
    if len(used_ids) != total_topics:
        raise RuntimeError("Topic ids are not unique")

    print(
        f"Built {total_topics} topics in {len(new_data)} steps "
        f"({sum(len(s['sub_steps']) for s in new_data)} sub-steps). "
        f"Matched {sum(matched_methods.values())} existing topics: "
        f"{dict(matched_methods)}"
    )
    return new_data


def main() -> int:
    html = fetch_html()
    data = build(html)

    NEW_DATA.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    fallback = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    fallback = fallback.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    FALLBACK_JS.write_text(f"window.A2Z_DATA = {fallback};\n", encoding="utf-8")

    print(f"Wrote {NEW_DATA} and {FALLBACK_JS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
