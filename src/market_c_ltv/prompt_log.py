"""Convert the AI prompt log Markdown into JSONL and a standalone HTML viewer.

Run with ``python -m market_c_ltv.prompt_log``. The Markdown file is the source;
the JSONL and HTML files in ``docs/ai_prompt_log`` are generated from it.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOG_DIR = PROJECT_ROOT / "docs" / "ai_prompt_log"

JSONL_NAME = "ai_prompts_log.jsonl"
HTML_NAME = "ai_prompts_log.html"

_RECORD_HEADING = re.compile(r"^## Prompt (\d+) — (.+?)\s*$")
_FIELD_LINE = re.compile(r"^- \*\*(.+?):\*\*(?: (.*))?$")
_NESTED_ITEM = re.compile(r"^\s+- (.*)$")
_CONTINUATION = re.compile(r"^\s+(\S.*)$")
_BULLET_ITEM = re.compile(r"^\s*- (.*)$")
_PROMPT_WRAPPER = re.compile(r'^\*"(.*)"\*$', re.DOTALL)
_INLINE_MARKUP = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*")

_FIELD_KEYS = {
    "Prompt used": "prompt",
    "AI output": "ai_output",
    "Independent validation & judgement": "validation",
}
_FIELD_LABELS = {key: label for label, key in _FIELD_KEYS.items()}


def parse_prompt_log(text: str, source: str = "ai_prompts_log.md") -> list[dict[str, Any]]:
    """Parse the prompt log Markdown into one record per ``## Prompt N — Title`` section."""
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    seen_fields: set[str] = set()
    last_key: str | None = None

    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        heading = _RECORD_HEADING.match(line)
        if heading:
            if current is not None:
                records.append(_finish_record(current, source))
            current = {
                "id": int(heading.group(1)),
                "title": heading.group(2),
                "line": number,
                "prompt": [],
                "ai_output": [],
                "validation": [],
            }
            seen_fields = set()
            last_key = None
            continue
        if line.startswith("## Prompt "):
            raise ValueError(f"{source}:{number}: malformed prompt heading {raw!r}")
        if line.startswith("## ") or line.strip() == "---":
            # A separator or non-prompt section closes the current record; addenda follow.
            if current is not None:
                records.append(_finish_record(current, source))
                current = None
            continue
        if current is None or not line.strip():
            continue

        field = _FIELD_LINE.match(line)
        if field:
            label = field.group(1)
            key = _FIELD_KEYS.get(label)
            if key is None:
                raise ValueError(f"{source}:{number}: unknown field label {label!r}")
            if key in seen_fields:
                raise ValueError(f"{source}:{number}: duplicate field {label!r}")
            seen_fields.add(key)
            last_key = key
            rest = (field.group(2) or "").strip()
            if key == "validation":
                if rest:
                    raise ValueError(f"{source}:{number}: validation takes nested bullets only")
            elif rest:
                current[key].append(rest)
            continue

        nested = _NESTED_ITEM.match(line)
        if nested:
            if last_key != "validation":
                raise ValueError(f"{source}:{number}: unrecognised line {raw!r}")
            current["validation"].append(nested.group(1).strip())
            continue

        continuation = _CONTINUATION.match(line)
        if continuation and last_key is not None:
            text_part = continuation.group(1).strip()
            if last_key == "validation":
                if not current["validation"]:
                    raise ValueError(f"{source}:{number}: continuation without a validation item")
                current["validation"][-1] = f"{current['validation'][-1]} {text_part}"
            else:
                current[last_key].append(text_part)
            continue

        raise ValueError(f"{source}:{number}: unrecognised line {raw!r}")

    if current is not None:
        records.append(_finish_record(current, source))
    return records


def parse_addenda(text: str) -> list[dict[str, Any]]:
    """Return the non-prompt ``## `` sections after the last prompt record.

    Each section becomes ``{"title": str, "items": [{"kind": "paragraph" | "bullet", "text": str}]}``.
    Wrapped lines are joined with one space; blank lines and ``---`` separators are skipped.
    """
    lines = text.splitlines()
    last_prompt = -1
    for index, raw in enumerate(lines):
        if _RECORD_HEADING.match(raw.rstrip()):
            last_prompt = index

    addenda: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    continuing = False
    for raw in lines[last_prompt + 1 :]:
        line = raw.rstrip()
        if line.startswith("## "):
            current = None
            if not line.startswith("## Prompt "):
                current = {"title": line[3:].strip(), "items": []}
                addenda.append(current)
            continuing = False
            continue
        stripped = line.strip()
        if current is None:
            continue
        if not stripped or stripped == "---":
            continuing = False
            continue
        bullet = _BULLET_ITEM.match(line)
        if bullet:
            current["items"].append({"kind": "bullet", "text": bullet.group(1).strip()})
        elif continuing:
            item = current["items"][-1]
            item["text"] = f"{item['text']} {stripped}"
        else:
            current["items"].append({"kind": "paragraph", "text": stripped})
        continuing = True
    return addenda


def _finish_record(draft: dict[str, Any], source: str) -> dict[str, Any]:
    location = f"{source}:{draft['line']}: Prompt {draft['id']}"
    missing = [
        _FIELD_LABELS[key] for key in ("prompt", "ai_output", "validation") if not draft[key]
    ]
    if missing:
        raise ValueError(f"{location} lacks {', '.join(missing)}")

    prompt = " ".join(draft["prompt"])
    wrapper = _PROMPT_WRAPPER.match(prompt)
    if wrapper is None:
        raise ValueError(f'{location}: prompt must be wrapped in *"..."*')

    return {
        "id": draft["id"],
        "title": draft["title"],
        "prompt": wrapper.group(1),
        "ai_output": " ".join(draft["ai_output"]),
        "validation": list(draft["validation"]),
        "source": source,
        "line": draft["line"],
    }


def document_header(text: str) -> tuple[str, str]:
    """Return the H1 title and the paragraph text that follows it."""
    title: str | None = None
    parts: list[str] = []
    for line in text.splitlines():
        if title is None:
            if line.startswith("# "):
                title = line[2:].strip()
            continue
        if line.startswith("## ") or line.strip() == "---":
            break
        if line.strip():
            parts.append(line.strip())
    if title is None:
        raise ValueError("document has no H1 title")
    return title, " ".join(parts)


def write_jsonl(records: Sequence[dict[str, Any]], path: Path) -> Path:
    """Write one JSON object per line as UTF-8."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return path


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file written by ``write_jsonl``."""
    # Split on "\n" only: str.splitlines also breaks on U+2028, which JSON leaves unescaped.
    text = Path(path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.split("\n") if line.strip()]


def _inline_html(text: str) -> str:
    """Escape text, then render inline code spans and **bold**."""
    escaped = html.escape(text)
    parts: list[str] = []
    position = 0
    for match in _INLINE_MARKUP.finditer(escaped):
        parts.append(escaped[position : match.start()])
        if match.group(1) is not None:
            parts.append(f"<code>{match.group(1)}</code>")
        else:
            parts.append(f"<strong>{match.group(2)}</strong>")
        position = match.end()
    parts.append(escaped[position:])
    return "".join(parts)


def _addendum_html(addendum: dict[str, Any]) -> str:
    parts: list[str] = []
    in_list = False
    for item in addendum["items"]:
        if item["kind"] == "bullet":
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{_inline_html(item['text'])}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False
        parts.append(f"<p>{_inline_html(item['text'])}</p>")
    if in_list:
        parts.append("</ul>")
    body = "".join(parts)
    return f'<section class="addendum"><h2>{html.escape(addendum["title"])}</h2>{body}</section>'


def _card_html(record: dict[str, Any]) -> str:
    items = "\n".join(f"<li>{_inline_html(item)}</li>" for item in record["validation"])
    return f"""<article class="card">
<details open>
<summary><span class="card-id">Prompt {int(record["id"])}</span> <span class="card-title">{html.escape(record["title"])}</span></summary>
<section>
<h3>Prompt</h3>
<blockquote>{_inline_html(record["prompt"])}</blockquote>
</section>
<section>
<h3>AI output</h3>
<p>{_inline_html(record["ai_output"])}</p>
</section>
<section>
<h3>Independent validation &amp; judgement</h3>
<ul>
{items}
</ul>
</section>
</details>
</article>"""


_STYLE = """
body { font-family: system-ui, sans-serif; line-height: 1.5; margin: 0 auto; max-width: 860px;
  padding: 24px 16px 48px; color: #1d1d1f; background: #fafafa; }
h1 { font-size: 1.6rem; margin-bottom: 0.25rem; }
.description { color: #444; }
.meta { color: #666; font-size: 0.9rem; }
#filter { width: 100%; box-sizing: border-box; padding: 8px 10px; font-size: 1rem;
  border: 1px solid #bbb; border-radius: 6px; margin: 16px 0 8px; }
#visible-count { color: #666; font-size: 0.9rem; margin-bottom: 16px; }
.card { background: #fff; border: 1px solid #ddd; border-radius: 8px; padding: 12px 16px;
  margin-bottom: 16px; }
summary { cursor: pointer; font-weight: 600; font-size: 1.05rem; }
.card-id { color: #0b5cad; margin-right: 6px; }
section { margin-top: 12px; }
h3 { font-size: 0.95rem; margin: 0 0 4px; color: #333; }
blockquote { margin: 0; padding: 8px 12px; background: #f3f6fa; border-left: 3px solid #0b5cad;
  white-space: pre-wrap; }
code { font-family: ui-monospace, Menlo, monospace; font-size: 0.9em; background: #f0f0f0;
  padding: 0 3px; border-radius: 3px; }
ul { margin: 0; padding-left: 20px; }
footer { margin-top: 32px; color: #666; font-size: 0.85rem; }
@media (prefers-color-scheme: dark) {
  body { color: #e6e6e6; background: #161618; }
  .description, .meta, #visible-count, footer { color: #aaa; }
  .card { background: #1f1f23; border-color: #333; }
  h3 { color: #ccc; }
  blockquote { background: #22262e; }
  code { background: #2a2a2e; }
  #filter { background: #1f1f23; color: #e6e6e6; border-color: #444; }
}
"""

_SCRIPT = """
(function () {
  var input = document.getElementById("filter");
  var cards = document.querySelectorAll(".card");
  var counter = document.getElementById("visible-count");
  input.addEventListener("input", function () {
    var query = input.value.trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (card) {
      var match = query === "" || card.textContent.toLowerCase().indexOf(query) !== -1;
      card.hidden = !match;
      if (match) { shown += 1; }
    });
    counter.textContent = shown + " of " + cards.length + " shown";
  });
})();
"""


def render_html(
    records: Sequence[dict[str, Any]],
    *,
    title: str,
    description: str,
    source_name: str,
    addenda: Sequence[dict[str, Any]] | None = None,
) -> str:
    """Render a self-contained HTML page with one collapsible card per prompt, then any addenda."""
    cards = "\n".join(_card_html(record) for record in records)
    addenda_html = "\n".join(_addendum_html(addendum) for addendum in addenda or ())
    escaped_title = html.escape(title)
    escaped_source = html.escape(source_name)
    count = len(records)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escaped_title}</title>
<style>{_STYLE}</style>
</head>
<body>
<header>
<h1>{escaped_title}</h1>
<p class="description">{_inline_html(description)}</p>
<p class="meta">{count} prompts recorded from {escaped_source}</p>
<input id="filter" type="search" placeholder="Filter prompts by text" aria-label="Filter prompts">
<p id="visible-count">{count} of {count} shown</p>
</header>
<main>
{cards}
{addenda_html}
</main>
<footer>
<p>Generated by market_c_ltv.prompt_log from {escaped_source}. The Markdown file is the source; edit it and regenerate this page instead of editing the HTML.</p>
</footer>
<script>{_SCRIPT}</script>
</body>
</html>
"""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert the AI prompt log Markdown into JSONL and a standalone HTML viewer."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_LOG_DIR / "ai_prompts_log.md")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_LOG_DIR)
    args = parser.parse_args(argv)

    text = args.input.read_text(encoding="utf-8")
    try:
        records = parse_prompt_log(text, source=args.input.name)
        addenda = parse_addenda(text)
        title, description = document_header(text)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    jsonl_path = write_jsonl(records, args.output_dir / JSONL_NAME)
    html_path = args.output_dir / HTML_NAME
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(
        render_html(
            records,
            title=title,
            description=description,
            source_name=args.input.name,
            addenda=addenda,
        ),
        encoding="utf-8",
    )

    validation_total = sum(len(record["validation"]) for record in records)
    print(f"Parsed {len(records)} prompt records with {validation_total} validation items")
    print(f"Wrote {jsonl_path}")
    print(f"Wrote {html_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
