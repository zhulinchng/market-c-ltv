"""Tests for the AI prompt log JSONL and HTML generator."""

from __future__ import annotations

import html
import json
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from market_c_ltv.prompt_log import (
    DEFAULT_LOG_DIR,
    document_header,
    main,
    parse_addenda,
    parse_prompt_log,
    read_jsonl,
    render_html,
    write_jsonl,
)

REAL_LOG = DEFAULT_LOG_DIR / "ai_prompts_log.md"

FIXTURE = """# Fixture Log

Intro with *emphasis* & "quotes".

---

## Prompt 1 — Nested & Wrapped <b>Title</b>
- **Prompt used:** *"Check `rows` where value < 3 & name is <script>alert("x")</script>."*
- **AI output:** Produced a table with `count` & totals.
  The second line continues the output.
- **Independent validation & judgement:**
  - First check with **bold** text.
  - Second check that wraps
    onto a continuation line & keeps going.

## Prompt 2 — Second Record
- **Prompt used:** *"Second prompt text."*
- **AI output:** Second output.
- **Independent validation & judgement:**
  - Only check.
"""

MISSING_OUTPUT = """## Prompt 1 — Missing Output
- **Prompt used:** *"A prompt."*
- **Independent validation & judgement:**
  - A check.
"""

ADDENDA_FIXTURE = (
    FIXTURE
    + """
---

## Addendum One & Notes

An audit paragraph that wraps
onto a second line with <i>markup</i>.

- First finding with `code`.
- Second finding that wraps
  onto a continuation line.

## Addendum Two

- Only bullet.
"""
)

UNKNOWN_LABEL = """## Prompt 1 — Unknown Label
- **Prompt used:** *"A prompt."*
- **AI output:** Output.
- **Reviewer notes:** Not a known field.
- **Independent validation & judgement:**
  - A check.
"""


class _TagCounter(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self.tags.append(tag)


class PromptLogParseTests(unittest.TestCase):
    def test_fixture_nested_bullets_wrapping_and_special_characters(self) -> None:
        records = parse_prompt_log(FIXTURE, source="fixture.md")

        self.assertEqual([r["id"] for r in records], [1, 2])
        first = records[0]
        self.assertEqual(first["title"], "Nested & Wrapped <b>Title</b>")
        self.assertEqual(first["line"], 7)
        self.assertEqual(first["source"], "fixture.md")
        self.assertEqual(
            first["prompt"],
            'Check `rows` where value < 3 & name is <script>alert("x")</script>.',
        )
        self.assertEqual(
            first["ai_output"],
            "Produced a table with `count` & totals. The second line continues the output.",
        )
        self.assertEqual(
            first["validation"],
            [
                "First check with **bold** text.",
                "Second check that wraps onto a continuation line & keeps going.",
            ],
        )
        self.assertEqual(records[1]["validation"], ["Only check."])

    def test_lines_before_first_prompt_are_ignored(self) -> None:
        text = "Preamble that is not a record.\n\n" + FIXTURE
        records = parse_prompt_log(text, source="fixture.md")
        self.assertEqual([r["id"] for r in records], [1, 2])

    def test_missing_ai_output_raises(self) -> None:
        with self.assertRaisesRegex(ValueError, "lacks AI output"):
            parse_prompt_log(MISSING_OUTPUT)

    def test_unknown_field_label_raises(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown field label 'Reviewer notes'"):
            parse_prompt_log(UNKNOWN_LABEL)

    def test_addenda_after_last_record_do_not_add_records(self) -> None:
        records = parse_prompt_log(ADDENDA_FIXTURE, source="fixture.md")
        self.assertEqual([r["id"] for r in records], [1, 2])
        self.assertEqual(records[1]["validation"], ["Only check."])

    def test_document_header_title_and_description(self) -> None:
        title, description = document_header(FIXTURE)
        self.assertEqual(title, "Fixture Log")
        self.assertEqual(description, 'Intro with *emphasis* & "quotes".')


class PromptLogAddendaTests(unittest.TestCase):
    def test_fixture_addenda_paragraphs_bullets_and_wrapping(self) -> None:
        self.assertEqual(
            parse_addenda(ADDENDA_FIXTURE),
            [
                {
                    "title": "Addendum One & Notes",
                    "items": [
                        {
                            "kind": "paragraph",
                            "text": "An audit paragraph that wraps onto a second line with <i>markup</i>.",
                        },
                        {"kind": "bullet", "text": "First finding with `code`."},
                        {
                            "kind": "bullet",
                            "text": "Second finding that wraps onto a continuation line.",
                        },
                    ],
                },
                {
                    "title": "Addendum Two",
                    "items": [{"kind": "bullet", "text": "Only bullet."}],
                },
            ],
        )

    def test_no_addenda_when_log_ends_with_prompt(self) -> None:
        self.assertEqual(parse_addenda(FIXTURE), [])


class PromptLogRealFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = REAL_LOG.read_text(encoding="utf-8")
        self.records = parse_prompt_log(self.text, source=REAL_LOG.name)

    def test_real_log_counts_and_titles(self) -> None:
        self.assertEqual([r["id"] for r in self.records], [1, 2, 3, 4])
        self.assertEqual(
            [len(r["validation"]) for r in self.records],
            [3, 3, 4, 2],
        )
        self.assertEqual(sum(len(r["validation"]) for r in self.records), 12)
        self.assertEqual(
            [r["title"] for r in self.records],
            [
                "Initial Data Audit & Schema Exploration",
                "Extreme-Value Diagnostics & Cohort Consistency",
                "Production Framework Verification & Cross-Market Comparison",
                "Reproducible Notebook, Visualizations & Executive Summary",
            ],
        )
        for record in self.records:
            self.assertFalse(record["prompt"].startswith("*"), record["id"])
            self.assertFalse(record["prompt"].startswith('"'), record["id"])
            self.assertFalse(record["prompt"].endswith('"'), record["id"])

    def test_real_log_has_no_addenda(self) -> None:
        self.assertEqual(parse_addenda(self.text), [])

    def test_jsonl_round_trip_matches_parse_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_jsonl(self.records, Path(tmp) / "log.jsonl")
            lines = path.read_text(encoding="utf-8").split("\n")
            self.assertEqual(lines[-1], "")
            for line in lines[:-1]:
                json.loads(line)
            self.assertEqual(read_jsonl(path), self.records)

    def test_every_real_validation_bullet_is_in_jsonl(self) -> None:
        bullets: list[str] = []
        in_validation = False
        for line in self.text.splitlines():
            if "**Independent validation & judgement:**" in line:
                in_validation = True
                continue
            if line.startswith("- ") or line.startswith("## ") or line.strip() == "---":
                in_validation = False
            if in_validation and line.startswith("  - "):
                bullets.append(line[4:])

        self.assertEqual(len(bullets), 12)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_jsonl(self.records, Path(tmp) / "log.jsonl")
            written = read_jsonl(path)
            jsonl_items = [item for record in written for item in record["validation"]]
            self.assertEqual(jsonl_items, bullets)


class PromptLogHtmlTests(unittest.TestCase):
    def test_html_renders_addenda_after_cards(self) -> None:
        records = parse_prompt_log(ADDENDA_FIXTURE, source="fixture.md")
        addenda = parse_addenda(ADDENDA_FIXTURE)
        page = render_html(
            records,
            title="Fixture Log",
            description="Description.",
            source_name="fixture.md",
            addenda=addenda,
        )

        self.assertIn('<section class="addendum"><h2>Addendum One &amp; Notes</h2>', page)
        self.assertIn(
            "<p>An audit paragraph that wraps onto a second line with &lt;i&gt;markup&lt;/i&gt;.</p>",
            page,
        )
        self.assertIn(
            "<ul><li>First finding with <code>code</code>.</li>"
            "<li>Second finding that wraps onto a continuation line.</li></ul>",
            page,
        )
        self.assertIn('<section class="addendum"><h2>Addendum Two</h2>', page)
        self.assertGreater(page.index('<section class="addendum">'), page.rindex("</article>"))
        self.assertEqual(page.count("<details"), len(records))

    def test_html_without_addenda_has_no_addendum_section(self) -> None:
        records = parse_prompt_log(FIXTURE, source="fixture.md")
        page = render_html(
            records, title="Fixture Log", description="Description.", source_name="fixture.md"
        )
        self.assertNotIn('class="addendum"', page)

    def test_html_escapes_titles_and_fixture_content(self) -> None:
        records = parse_prompt_log(FIXTURE, source="fixture.md")
        page = render_html(
            records,
            title="Fixture Log",
            description='Intro with *emphasis* & "quotes".',
            source_name="fixture.md",
        )

        for record in records:
            self.assertIn(html.escape(record["title"]), page)
        self.assertNotIn('<script>alert("x")</script>', page)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", page)
        self.assertIn("<code>rows</code>", page)
        self.assertIn("<strong>bold</strong>", page)

    def test_html_structure_for_real_log(self) -> None:
        text = REAL_LOG.read_text(encoding="utf-8")
        records = parse_prompt_log(text, source=REAL_LOG.name)
        addenda = parse_addenda(text)
        page = render_html(
            records,
            title="Record of AI Prompts & Validation Log",
            description="Description text.",
            source_name=REAL_LOG.name,
            addenda=addenda,
        )

        for record in records:
            self.assertIn(html.escape(record["title"]), page)
        self.assertEqual(page.count("<details"), len(records))
        self.assertEqual(page.count("</details>"), len(records))
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertIn("Markdown file is the source", page)
        self.assertNotIn('class="addendum"', page)

        parser = _TagCounter()
        parser.feed(page)
        parser.close()
        self.assertEqual(parser.tags.count("details"), len(records))


class PromptLogMainTests(unittest.TestCase):
    def test_main_writes_both_outputs_and_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            status = main(["--input", str(REAL_LOG), "--output-dir", str(out)])
            self.assertEqual(status, 0)
            self.assertTrue((out / "ai_prompts_log.jsonl").is_file())
            self.assertTrue((out / "ai_prompts_log.html").is_file())
            self.assertEqual(len(read_jsonl(out / "ai_prompts_log.jsonl")), 4)
            page = (out / "ai_prompts_log.html").read_text(encoding="utf-8")
            self.assertNotIn('class="addendum"', page)


if __name__ == "__main__":
    unittest.main()
