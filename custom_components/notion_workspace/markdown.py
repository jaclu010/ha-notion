"""Convert Notion-flavored Markdown (markdown v2) to markdown Home Assistant can render.

Notion-flavored Markdown is CommonMark with GFM tables, task lists and strikethrough, plus
XML-like tags: blocks (callouts, toggles, columns, tabs, styled tables, media, sub-pages) and
inline elements (mentions, dates, colours, underline). A tagged block's title follows the
opening tag, and its children follow a blank line, unindented. Literal tags in text arrive
escaped (`\\<tag>` or `&lt;tag&gt;`).

Home Assistant's markdown card renders GFM and a small set of HTML, so plain markdown passes
through and only the tags are rewritten. No Home Assistant imports, so this module is unit
tested on its own.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

# HTML tags kept from the page text (with safe attributes only). Notion-flavored Markdown only
# uses b, i, s, u and br; the others are allowed so that nothing harmless is lost.
ALLOWED_HTML = frozenset({"a", "b", "br", "code", "del", "em", "i", "img", "s", "strong", "u"})

# Inline tags: a line starting with one of these is a paragraph, not a block tag.
INLINE_TAGS = frozenset(
    {
        "mention",
        "date",
        "span",
        "link-preview",
        "a",
        "b",
        "br",
        "code",
        "del",
        "em",
        "i",
        "img",
        "s",
        "strong",
        "u",
    }
)
# Blocks whose children are shown as they are.
UNWRAP_TAGS = frozenset(
    {
        "columns",
        "column",
        "tabs",
        "synced-block",
        "synced-block-reference",
        "meeting-notes",
        "meeting-notes-section-notes",
        "meeting-notes-section-summary",
        "mail",
    }
)
# Blocks that are left out.
DROP_TAGS = frozenset(
    {"meeting-notes-section-transcript", "colgroup", "col", "table-of-contents", "breadcrumb", "custom-block"}
)
MEDIA_TAGS = frozenset(
    {"image", "file", "pdf", "video", "audio", "bookmark", "embed", "external_object_instance"}
)
LINK_TAGS = {"page": "📄", "database": "🗂️", "folder": "📁"}
HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4}
# Deeper block nesting is shown as plain text (Notion's own limit is far lower; this only keeps a
# malformed page from exhausting the stack).
MAX_DEPTH = 40

# Attributes kept on allowed HTML tags; everything else (event handlers, styles) is dropped.
SAFE_ATTRIBUTES = frozenset({"href", "src", "alt", "title", "colspan", "rowspan"})

_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
_OPEN_TAG_RE = re.compile(r'^(\s*)<([a-z][\w-]*)((?:\s+[\w-]+="[^"]*")*)\s*(/?)>(.*)$', re.DOTALL)
_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})")
_CLOSE_TAG_RE = re.compile(r"</([a-z][\w-]*)>$")
_CODE_SPAN_RE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_SPAN_RE = re.compile(r"<span\b[^>]*>(.*?)</span>", re.DOTALL)
_MENTION_RE = re.compile(r"<mention\b([^>]*?)(?<!/)>(.*?)</mention>", re.DOTALL)
_MENTION_SELF_RE = re.compile(r"<mention\b([^>]*?)/>")
_DATE_RE = re.compile(r"<date\b([^>]*?)/>")
_LINK_PREVIEW_RE = re.compile(r"<link-preview\b([^>]*?)/>")
_CITATION_RE = re.compile(r"\[\^([^\]]+)\]")
# $x + y$: not after a backslash, word character or $, no space just inside the dollars, and not
# followed by a digit (so "$5 and $10" stays text).
_INLINE_MATH_RE = re.compile(r"(?<![\\\w$])\$(?=\S)([^$\n]*?[^\s\\])\$(?![\w$])")
_ANY_TAG_RE = re.compile(r"</?([a-z][\w-]*)\b[^>]*?/?>")
_TAG_ATTR_RE = re.compile(r"""([\w-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?""")
_TAG_PARTS_RE = re.compile(r"^<(/?)([a-z][\w-]*)\b(.*?)(/?)>$", re.DOTALL)
_NOTION_ICON_RE = re.compile(r"^[\w./:-]+$")
_EXPIRING_RE = re.compile(
    r"prod-files-secure|secure\.notion-static\.com|X-Amz-|file\.notion\.so", re.IGNORECASE
)


@dataclass(slots=True)
class MarkdownResult:
    """Converted markdown plus things worth logging."""

    markdown: str
    unknown_tags: set[str] = field(default_factory=set)
    has_expiring_files: bool = False


@dataclass(slots=True)
class _Tag:
    """A block tag with its body lines (None when self-closing)."""

    name: str
    attrs: dict[str, str]
    indent: str
    body: list[str] | None


@dataclass(slots=True)
class _Verbatim:
    """A fenced code block, copied as it is."""

    lines: list[str]


@dataclass(slots=True)
class _Math:
    """A display equation between bare $$ lines."""

    indent: str
    lines: list[str]


def _attrs(text: str) -> dict[str, str]:
    return dict(_ATTR_RE.findall(text))


def _is_http(url: str) -> bool:
    return url.startswith(("http://", "https://"))


def _dedent(line: str, indent: str) -> str:
    if indent and line.startswith(indent):
        return line[len(indent) :]
    return line.lstrip(" \t") if indent and not line[: len(indent)].strip() else line


def _fence_end(lines: list[str], start: int, fence: str) -> int:
    """Index of the line closing the fence opened at start (the last line when unclosed)."""
    char = fence[0]
    for j in range(start + 1, len(lines)):
        stripped = lines[j].strip()
        if stripped.startswith(fence) and not stripped.strip(char):
            return j
    return len(lines) - 1


def _pair_tags(lines: list[str]) -> dict[int, int]:
    """Match block tag openings to their closing lines in one pass (opening index -> closing index).

    A closing line is `</name>` on its own, or text ending with it. Fenced code is skipped.
    Unclosed tags get no entry. One pass keeps long or malformed pages linear.
    """
    pairs: dict[int, int] = {}
    open_tags: dict[str, list[int]] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        fence = _FENCE_RE.match(line)
        if fence:
            i = _fence_end(lines, i, fence.group(2)) + 1
            continue
        stripped = line.strip()
        match = _OPEN_TAG_RE.match(line)
        if match and match.group(2) not in INLINE_TAGS:
            name, self_closing, rest = match.group(2), match.group(4), match.group(5)
            if not self_closing and not rest.rstrip().endswith(f"</{name}>"):
                open_tags.setdefault(name, []).append(i)
        else:
            closing = _CLOSE_TAG_RE.search(stripped)
            if closing and open_tags.get(closing.group(1)):
                pairs[open_tags[closing.group(1)].pop()] = i
        i += 1
    return pairs


def _tokens(lines: list[str]) -> Iterator[str | _Tag | _Verbatim | _Math]:
    """Split lines into plain lines, code blocks, equations and block tags."""
    pairs = _pair_tags(lines)
    i = 0
    while i < len(lines):
        line = lines[i]
        fence = _FENCE_RE.match(line)
        if fence:
            end = _fence_end(lines, i, fence.group(2))
            yield _Verbatim(lines[i : end + 1])
            i = end + 1
            continue
        if line.strip() == "$$":
            end = next((k for k in range(i + 1, len(lines)) if lines[k].strip() == "$$"), None)
            if end is not None:
                indent = line[: len(line) - len(line.lstrip())]
                yield _Math(indent, [_dedent(inner, indent) for inner in lines[i + 1 : end]])
                i = end + 1
                continue
        match = _OPEN_TAG_RE.match(line)
        if match and match.group(2) not in INLINE_TAGS:
            indent, name, attr_text, self_closing, rest = match.groups()
            attrs = _attrs(attr_text)
            close = f"</{name}>"
            if self_closing:
                yield _Tag(name, attrs, indent, None)
                i += 1
                continue
            if rest.rstrip().endswith(close):
                yield _Tag(name, attrs, indent, [rest.rstrip()[: -len(close)]])
                i += 1
                continue
            end = pairs.get(i)
            if end is not None:
                body = [_dedent(inner, indent) for inner in lines[i + 1 : end]]
                last = _dedent(lines[end], indent).rstrip()
                if last.strip() != close:
                    body.append(last[: -len(close)])
                yield _Tag(name, attrs, indent, ([rest] if rest.strip() else []) + body)
                i = end + 1
                continue
        yield line
        i += 1


def _split_title(body: list[str]) -> tuple[list[str], list[str]]:
    """A container's title (up to the first blank line) and its children."""
    for k, line in enumerate(body):
        if not line.strip():
            return body[:k], body[k + 1 :]
    return body, []


def _trim(lines: list[str]) -> list[str]:
    """Drop leading and trailing blank lines and collapse runs of blank lines."""
    out: list[str] = []
    for line in lines:
        if line.strip() or (out and out[-1].strip()):
            out.append(line if line.strip() else "")
    while out and not out[-1]:
        out.pop()
    return out


class _Renderer:
    def __init__(self) -> None:
        self.unknown: set[str] = set()
        self.depth = 0

    # Inline

    def inline(self, text: str) -> str:
        """Rewrite inline tags, leaving code spans alone."""
        out: list[str] = []
        pos = 0
        for match in _CODE_SPAN_RE.finditer(text):
            out.append(self._inline_text(text[pos : match.start()]))
            out.append(match.group(0))
            pos = match.end()
        out.append(self._inline_text(text[pos:]))
        return "".join(out)

    def _inline_text(self, text: str) -> str:
        if not text:
            return text
        text = text.replace("\\<", "&lt;")
        previous = None
        while previous != text:
            previous = text
            text = _SPAN_RE.sub(r"\1", text)
        text = _MENTION_SELF_RE.sub(lambda m: self._mention(_attrs(m.group(1)), ""), text)
        text = _MENTION_RE.sub(lambda m: self._mention(_attrs(m.group(1)), m.group(2)), text)
        text = _DATE_RE.sub(lambda m: self._date(_attrs(m.group(1))), text)
        text = _LINK_PREVIEW_RE.sub(lambda m: self._link(_attrs(m.group(1)).get("url", ""), ""), text)
        text = _CITATION_RE.sub(lambda m: self._link(m.group(1), ""), text)
        text = _INLINE_MATH_RE.sub(r"`\1`", text)
        return _ANY_TAG_RE.sub(self._sweep_tag, text)

    def _sweep_tag(self, match: re.Match[str]) -> str:
        name = match.group(1)
        if name in ALLOWED_HTML:
            return _safe_tag(match.group(0))
        self.unknown.add(name)
        return ""

    @staticmethod
    def _link(url: str, label: str) -> str:
        return f"[{label or '↗'}]({url})" if _is_http(url) else label

    def _mention(self, attrs: dict[str, str], label: str) -> str:
        url = attrs.get("url", "")
        label = self._inline_text(label.strip())
        if url.startswith(("user://", "group://")):
            return f"@{label}"
        return self._link(url, label)

    @staticmethod
    def _date(attrs: dict[str, str]) -> str:
        text = attrs.get("start", "")
        if attrs.get("start-time"):
            text += f" {attrs['start-time']}"
        if attrs.get("end") or attrs.get("end-time"):
            end = attrs.get("end", "")
            if attrs.get("end-time"):
                end = f"{end} {attrs['end-time']}".strip()
            text += f" → {end}"
        return text

    # Blocks

    def blocks(self, lines: list[str]) -> list[str]:
        out: list[str] = []
        for token in _tokens(lines):
            if isinstance(token, str):
                out.append(self.inline(token) if token.strip() else "")
            elif isinstance(token, _Verbatim):
                out += ["", *token.lines, ""]
            elif isinstance(token, _Math):
                fence = f"{token.indent}```"
                out += ["", fence, *(f"{token.indent}{line}" for line in token.lines), fence, ""]
            else:
                block = _trim(self.tag(token))
                if block:
                    out += ["", *(f"{token.indent}{line}" if line else "" for line in block), ""]
        return out

    def tag(self, tag: _Tag) -> list[str]:
        if self.depth >= MAX_DEPTH:
            return [self.inline(line) for line in tag.body or [] if line.strip()]
        self.depth += 1
        try:
            return self._tag(tag)
        finally:
            self.depth -= 1

    def _tag(self, tag: _Tag) -> list[str]:
        name, attrs, body = tag.name, tag.attrs, tag.body
        if name in DROP_TAGS:
            return []
        if body is None:
            return self.empty_tag(name, attrs)
        if name == "p":
            return self.blocks(body)
        if name in HEADING_TAGS:
            title = " ".join(line.strip() for line in body if line.strip())
            return [f"{'#' * HEADING_TAGS[name]} {self.inline(title)}"]
        if name == "quote":
            return self.quote(self.blocks(body))
        if name == "callout":
            return self.callout(attrs, body)
        if name == "toggle":
            return self.toggle(attrs, body)
        if name in ("ul", "ol"):
            return self.list_block("1. " if name == "ol" else "- ", body)
        if name in ("li", "todo"):
            return self.item(self.marker(name, attrs, "- "), body)
        if name == "tab":
            return self.tab(attrs, body)
        if name == "table":
            return self.table(body)
        if name == "equation":
            return ["```", *(line.strip() for line in body if line.strip()), "```"]
        if name in MEDIA_TAGS:
            return [self.media(name, attrs, " ".join(line.strip() for line in body))]
        if name in LINK_TAGS:
            return [self.page_link(name, attrs, " ".join(line.strip() for line in body))]
        if name not in UNWRAP_TAGS:
            self.unknown.add(name)
        return self.blocks(body)

    def empty_tag(self, name: str, attrs: dict[str, str]) -> list[str]:
        if name == "p":
            return ["&nbsp;"]
        if name == "unknown":
            self.unknown.add(f"unknown({attrs.get('alt', '?')})")
            return []
        if name in MEDIA_TAGS:
            return [self.media(name, attrs, "")]
        if name in LINK_TAGS:
            return [self.page_link(name, attrs, "")]
        self.unknown.add(name)
        return []

    @staticmethod
    def marker(name: str, attrs: dict[str, str], bullet: str) -> str:
        if name == "todo":
            return "- [x] " if attrs.get("checked") == "true" else "- [ ] "
        return bullet

    def item(self, marker: str, body: list[str]) -> list[str]:
        title, children = _split_title(body)
        if title and title[0].strip() == "<p />":
            title = title[1:]
        pad = " " * len(marker)
        title_lines = [self.inline(line.strip()) for line in title] or [""]
        lines = [marker + title_lines[0], *(pad + line for line in title_lines[1:])]
        child_lines = _trim(self.blocks(children))
        if child_lines:
            lines.append("")
            lines += [pad + line if line else "" for line in child_lines]
        return lines

    def list_block(self, bullet: str, body: list[str]) -> list[str]:
        lines: list[str] = []
        for token in _tokens(body):
            if isinstance(token, _Tag) and token.name in ("li", "todo") and token.body is not None:
                lines += self.item(self.marker(token.name, token.attrs, bullet), token.body)
            elif isinstance(token, str):
                if token.strip():
                    lines.append(self.inline(token))
            elif isinstance(token, _Tag):
                lines += _trim(self.tag(token))
            elif isinstance(token, _Verbatim):
                lines += token.lines
            else:
                lines += ["```", *token.lines, "```"]
        return lines

    @staticmethod
    def quote(lines: list[str]) -> list[str]:
        return [f"> {line}" if line else ">" for line in _trim(lines)]

    def callout(self, attrs: dict[str, str], body: list[str]) -> list[str]:
        icon = attrs.get("icon", "")
        if _NOTION_ICON_RE.match(icon):
            icon = ""  # a Notion icon name, not an emoji
        inner = _trim(self.blocks(body))
        if icon:
            if inner and not re.match(r"^([#>|<`-]|\d+[.)]\s)", inner[0]):
                inner[0] = f"{icon} {inner[0]}"
            else:
                inner.insert(0, icon)
        return self.quote(inner)

    def toggle(self, attrs: dict[str, str], body: list[str]) -> list[str]:
        title, children = _split_title(body)
        summary = self.inline(" ".join(line.strip() for line in title))
        heading = attrs.get("heading", "")
        child_lines = _trim(self.blocks(children))
        if heading in HEADING_TAGS:
            if not child_lines:
                return [f"{'#' * HEADING_TAGS[heading]} {summary}"]
            summary = f"<strong>{summary}</strong>"
        return ["<details>", f"<summary>{summary}</summary>", "", *child_lines, "", "</details>"]

    def tab(self, attrs: dict[str, str], body: list[str]) -> list[str]:
        title, children = _split_title(body)
        icon = attrs.get("icon", "")
        icon = "" if _NOTION_ICON_RE.match(icon) else icon
        label = " ".join(p for p in (icon, self.inline(" ".join(line.strip() for line in title))) if p)
        child_lines = _trim(self.blocks(children))
        return [f"**{label}**", *([""] + child_lines if child_lines else [])] if label else child_lines

    def media(self, name: str, attrs: dict[str, str], caption: str) -> str:
        url = next(
            (u for u in (attrs.get("source", ""), attrs.get("src", ""), attrs.get("url", "")) if _is_http(u)),
            "",
        )
        label = self.inline(caption.strip())
        if name == "image":
            return f"![{label}]({url})" if url else label
        label = label or url.rsplit("/", 1)[-1].split("?", 1)[0] or "file"
        return f"📎 [{label}]({url})" if url else f"📎 {label}"

    def page_link(self, name: str, attrs: dict[str, str], title: str) -> str:
        url = attrs.get("url", "")
        icon = attrs.get("icon", "")
        icon = icon if icon and not _NOTION_ICON_RE.match(icon) else LINK_TAGS[name]
        label = self.inline(title.strip()) or name
        return f"{icon} [{label}]({url})" if _is_http(url) else f"{icon} {label}"

    def table(self, body: list[str]) -> list[str]:
        raw = "".join(body)
        rows = [
            [
                self.inline(cell.strip()).replace("|", "\\|")
                for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, re.DOTALL)
            ]
            for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", raw, re.DOTALL)
        ]
        rows = [row for row in rows if row]
        if not rows:
            return []
        width = max(len(row) for row in rows)
        rows = [row + [""] * (width - len(row)) for row in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "|" + "|".join("---" for _ in range(width)) + "|"]
        lines += ["| " + " | ".join(row) + " |" for row in rows[1:]]
        return lines


def _safe_url(value: str) -> bool:
    return value.strip().lower().startswith(("http://", "https://", "mailto:", "#"))


def _safe_tag(tag: str) -> str:
    """An allowed HTML tag with only safe attributes, and links only to http(s), mailto or anchors.

    Page content comes from anyone who can edit the Notion page; Home Assistant's frontend
    sanitizes markdown too, this keeps what the integration hands over harmless on its own.
    """
    parts = _TAG_PARTS_RE.match(tag)
    if not parts:
        return ""
    closing, name, attr_text, self_closing = parts.groups()
    if closing:
        return f"</{name}>"
    kept = []
    for attr, double, single, bare in _TAG_ATTR_RE.findall(attr_text):
        attr = attr.lower()
        value = double or single or bare
        if attr not in SAFE_ATTRIBUTES:
            continue
        if attr in ("href", "src") and not _safe_url(value):
            continue
        kept.append(f'{attr}="{value.replace(chr(34), "&quot;")}"' if value else attr)
    inner = "".join(f" {a}" for a in kept)
    return f"<{name}{inner}{' /' if self_closing else ''}>"


def convert_markdown(text: str) -> MarkdownResult:
    """Convert Notion-flavored Markdown (v2) to Home Assistant friendly markdown."""
    text = (text or "").replace("\r\n", "\n")
    renderer = _Renderer()
    lines = _trim(renderer.blocks(text.split("\n")))
    return MarkdownResult("\n".join(lines), renderer.unknown, bool(_EXPIRING_RE.search(text)))
