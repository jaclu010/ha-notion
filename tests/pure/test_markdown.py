"""Tests for the Notion-flavored Markdown (v2) converter.

The inputs follow Notion's Notion-flavored Markdown specification; the content is invented.
"""

from custom_components.notion_workspace.markdown import convert_markdown


def md(text: str) -> str:
    return convert_markdown(text).markdown


# Plain CommonMark and GFM pass through.


def test_paragraphs_headings_and_hard_breaks() -> None:
    text = "# Water\n\nFirst paragraph\\\nsecond line\n\nAnother paragraph\n\n#### Small heading"
    assert md(text) == text


def test_lists_and_task_lists_pass_through() -> None:
    text = "- one\n  - nested\n- two\n\n1. first\n   1. a\n\n- [ ] open\n- [x] done"
    assert md(text) == text


def test_pipe_table_passes_through() -> None:
    text = "| Fuse | Circuit |\n| --- | --- |\n| 1 | Kitchen \\| hall |"
    assert md(text) == text


def test_inline_markdown_passes_through() -> None:
    text = "**bold** *italic* ~~gone~~ `code` [link](https://example.com) :smile:"
    assert md(text) == text


def test_code_block_is_verbatim() -> None:
    text = '````python\nif x:\n    print("<callout>")\n```\n````'
    assert md(text) == text


def test_tags_inside_code_spans_are_kept() -> None:
    assert md('Use `<mention url="user://1">X</mention>` here') == (
        'Use `<mention url="user://1">X</mention>` here'
    )


def test_display_and_inline_math() -> None:
    assert md("$$\nE = mc^2\n$$") == "```\nE = mc^2\n```"
    assert md("Area is $\\pi r^2$ here") == "Area is `\\pi r^2` here"
    assert md("It costs $5 and $10") == "It costs $5 and $10"
    assert md("Escaped \\$5 and \\$6") == "Escaped \\$5 and \\$6"


def test_equation_block_tag() -> None:
    assert md('<equation color="blue">x + y = z</equation>') == "```\nx + y = z\n```"


# Inline tags.


def test_underline_bold_and_colour() -> None:
    text = (
        '<u>under</u> <b> spaced </b> <span color="orange"><u>word</u></span> <span color="red_bg">red</span>'
    )
    assert md(text) == "<u>under</u> <b> spaced </b> <u>word</u> red"


def test_mentions() -> None:
    text = (
        'Ask <mention url="user://u1">Alex</mention> and <mention url="group://g1">Family</mention> '
        'about <mention url="https://www.notion.so/abc">Packing list</mention>, '
        '<mention url="https://www.notion.so/def" type="database">Recipes</mention> '
        'and <mention url="https://www.notion.so/ghi" /> or <mention url="collection://c1">Tasks</mention>.'
    )
    assert md(text) == (
        "Ask @Alex and @Family about [Packing list](https://www.notion.so/abc), "
        "[Recipes](https://www.notion.so/def) and [↗](https://www.notion.so/ghi) or Tasks."
    )


def test_dates() -> None:
    assert md('Due <date start="2027-01-10" />') == "Due 2027-01-10"
    assert md('At <date start="2027-01-10" start-time="14:00" time-zone="Europe/Stockholm" />') == (
        "At 2027-01-10 14:00"
    )
    assert md('<date start="2027-01-10" end="2027-01-12" /> trip') == "2027-01-10 → 2027-01-12 trip"
    assert md('<date start="2027-01-10" start-time="09:00" end-time="10:30" />') == "2027-01-10 09:00 → 10:30"


def test_link_preview_and_citation() -> None:
    assert md('See <link-preview url="https://example.com/issue/1" source="github" />') == (
        "See [↗](https://example.com/issue/1)"
    )
    assert md("A fact.[^https://example.com/source]") == "A fact.[↗](https://example.com/source)"


def test_escaped_tags_stay_text() -> None:
    result = convert_markdown("Type \\<details> or &lt;b&gt; literally")
    assert result.markdown == "Type &lt;details> or &lt;b&gt; literally"
    assert not result.unknown_tags


# Block tags.


def test_empty_paragraph_and_coloured_paragraph() -> None:
    assert md("A\n\n<p />\n\nB") == "A\n\n&nbsp;\n\nB"
    assert md('<p color="gray">Quiet text</p>') == "Quiet text"


def test_heading_tags() -> None:
    assert md('<h2 color="blue">Electricity</h2>') == "## Electricity"
    assert md('<h4 color="red">\nSmall\n</h4>') == "#### Small"


def test_callout_becomes_blockquote_with_icon() -> None:
    text = '<callout icon="💡" color="yellow_bg">\nClose the main valve first\n\n- it is under the sink\n</callout>'
    assert md(text) == "> 💡 Close the main valve first\n>\n> - it is under the sink"


def test_callout_notion_icon_is_dropped() -> None:
    assert md('<callout icon="icons/bell_gray">\nHello\n</callout>') == "> Hello"
    assert md('<callout icon="⚠️">Careful</callout>') == "> ⚠️ Careful"


def test_quote_with_children() -> None:
    text = '<quote color="purple_bg">\nTitle text\n\n- child bullet\n\n<callout icon="💡" color="yellow_bg">\nCallout body child\n</callout>\n</quote>'
    assert md(text) == "> Title text\n>\n> - child bullet\n>\n> > 💡 Callout body child"


def test_plain_quote_passes_through() -> None:
    assert md("> A short quote") == "> A short quote"


def test_toggle() -> None:
    text = "<toggle>\nMore details\n\nHidden **content**\n\n- a list\n</toggle>"
    assert md(text) == (
        "<details>\n<summary>More details</summary>\n\nHidden **content**\n\n- a list\n\n</details>"
    )


def test_toggle_heading() -> None:
    text = '<toggle heading="h2" color="blue">\nWinter checklist\n\nDrain the garden tap\n</toggle>'
    assert md(text) == (
        "<details>\n<summary><strong>Winter checklist</strong></summary>\n\nDrain the garden tap\n\n</details>"
    )
    assert md('<toggle heading="h3">\nEmpty section\n</toggle>') == "### Empty section"


def test_list_item_tags_with_children() -> None:
    text = '<ul>\n<li color="red">\nBuy paint\n\nWhite, 2 litres\n</li>\n<li>\nSand the door\n</li>\n</ul>'
    assert md(text) == "- Buy paint\n\n  White, 2 litres\n- Sand the door"


def test_ordered_list_tags() -> None:
    text = '<ol type="a">\n<li>\nFirst\n</li>\n<li>\nSecond\n\n- detail\n</li>\n</ol>'
    assert md(text) == "1. First\n1. Second\n\n   - detail"


def test_todo_tags() -> None:
    assert md('<todo checked="true" color="green">Done thing</todo>') == "- [x] Done thing"
    assert md('<todo checked="false">\nOpen thing\n\nwith a note\n</todo>') == (
        "- [ ] Open thing\n\n      with a note"
    )


def test_tags_nested_in_a_plain_list_item_keep_its_indent() -> None:
    text = '- item\n\n  <callout icon="💡">\n  Tip\n  </callout>\n- next'
    assert md(text) == "- item\n\n  > 💡 Tip\n\n- next"


def test_columns_are_unwrapped() -> None:
    text = (
        '<columns>\n<column ratio="50">\nLeft\n</column>\n<column ratio="50">\nRight\n</column>\n</columns>'
    )
    assert md(text) == "Left\n\nRight"


def test_tabs_become_bold_titles() -> None:
    text = '<tabs>\n<tab icon="🍎">\nFruit\n\nApples and pears\n</tab>\n<tab icon="icons/leaf">\nGreens\n</tab>\n</tabs>'
    assert md(text) == "**🍎 Fruit**\n\nApples and pears\n\n**Greens**"


def test_styled_table_to_gfm() -> None:
    text = (
        '<table fit-page-width="true" header-row="true" header-column="false">\n'
        '<colgroup>\n<col width="180" color="blue" />\n<col />\n</colgroup>\n'
        "<tr>\n<th>Item</th>\n<th>Note</th>\n</tr>\n"
        '<tr color="red">\n<td>A | B</td>\n<td color="blue">**bold**<br />second line</td>\n</tr>\n'
        "</table>"
    )
    assert md(text) == "| Item | Note |\n|---|---|\n| A \\| B | **bold**<br />second line |"


def test_media() -> None:
    text = (
        "![Front door](https://example.com/door.png)\n\n"
        '<image source="https://example.com/boiler.png" color="gray">Boiler</image>\n\n'
        '<pdf source="https://example.com/manual.pdf">Manual</pdf>\n\n'
        '<file source="https://example.com/a.zip" url="https://www.notion.so/file1">Archive</file>\n\n'
        '<video source="https://example.com/v.mp4" />\n\n'
        '<bookmark source="https://example.com/">Shop</bookmark>\n\n'
        '<external_object_instance integration="github">Repo</external_object_instance>'
    )
    assert md(text) == (
        "![Front door](https://example.com/door.png)\n\n"
        "![Boiler](https://example.com/boiler.png)\n\n"
        "📎 [Manual](https://example.com/manual.pdf)\n\n"
        "📎 [Archive](https://example.com/a.zip)\n\n"
        "📎 [v.mp4](https://example.com/v.mp4)\n\n"
        "📎 [Shop](https://example.com/)\n\n"
        "📎 Repo"
    )


def test_file_without_a_link_gets_a_neutral_label() -> None:
    assert md('<file source="UPLOAD_REFERENCE" />') == "📎 file"


def test_pages_databases_and_folders() -> None:
    text = (
        '<page url="https://www.notion.so/abc" color="blue">Sub page</page>\n\n'
        '<database url="https://www.notion.so/def" data-source-url="collection://d1" inline="true" icon="🍲">Recipes</database>\n\n'
        '<database url="https://www.notion.so/ghi">Tasks</database>\n\n'
        '<folder url="https://www.notion.so/jkl">Archive</folder>'
    )
    assert md(text) == (
        "📄 [Sub page](https://www.notion.so/abc)\n\n"
        "🍲 [Recipes](https://www.notion.so/def)\n\n"
        "🗂️ [Tasks](https://www.notion.so/ghi)\n\n"
        "📁 [Archive](https://www.notion.so/jkl)"
    )


def test_synced_blocks_are_unwrapped() -> None:
    text = '<synced-block url="https://www.notion.so/s1">\nShared text\n</synced-block>\n\n<synced-block-reference url="https://www.notion.so/s1" notice="x">\nShared text\n</synced-block-reference>'
    assert md(text) == "Shared text\n\nShared text"


def test_meeting_notes_drop_transcript() -> None:
    text = (
        '<meeting-notes attendees="user://u1">\nWeekly planning\n\n'
        "<meeting-notes-section-notes>\nBuy a ladder\n</meeting-notes-section-notes>\n\n"
        "<meeting-notes-section-summary>\nLadder on Saturday\n</meeting-notes-section-summary>\n\n"
        "<meeting-notes-section-transcript>\nTranscript omitted\n</meeting-notes-section-transcript>\n"
        "</meeting-notes>"
    )
    assert md(text) == "Weekly planning\n\nBuy a ladder\n\nLadder on Saturday"


def test_dropped_and_unknown_blocks_are_reported() -> None:
    result = convert_markdown(
        'Before\n\n<table-of-contents color="gray" />\n\n<unknown url="https://x" alt="form" />\n\n'
        '<custom-block definition-id="d1" />\n\n<weird>Text</weird>\n\nAfter'
    )
    assert result.markdown == "Before\n\nText\n\nAfter"
    assert result.unknown_tags == {"unknown(form)", "weird"}


def test_unclosed_block_tag_is_text() -> None:
    result = convert_markdown('<callout icon="💡">\nNo end')
    assert result.markdown == "No end"
    assert result.unknown_tags == {"callout"}


def test_expiring_file_detection() -> None:
    result = convert_markdown(
        "![photo](https://prod-files-secure.s3.us-west-2.amazonaws.com/a.png?X-Amz-Expires=3600)"
    )
    assert result.has_expiring_files
    assert not convert_markdown("![photo](https://example.com/a.png)").has_expiring_files


def test_html_attributes_are_sanitized() -> None:
    """1.0: allowed tags keep only safe attributes; script links and event handlers are dropped."""
    result = convert_markdown(
        'Text <a href="javascript:alert(1)" onclick="x()">link</a> '
        '<img src="https://example.com/a.png" onerror="alert(1)" alt="pic"> '
        '<span style="color:red">red</span> <b onmouseover="x()">bold</b>'
    )
    assert "javascript" not in result.markdown
    assert "onclick" not in result.markdown and "onerror" not in result.markdown
    assert "onmouseover" not in result.markdown
    assert '<img src="https://example.com/a.png" alt="pic">' in result.markdown
    assert "<a>link</a>" in result.markdown
    assert "<b>bold</b>" in result.markdown


def test_whole_page() -> None:
    """A realistic page combining the constructs, as Notion returns it with markdown_version v2."""
    page = (
        "## Water\n\n"
        '<callout icon="💡" color="yellow_bg">\nThe main valve is under the sink.\n</callout>\n\n'
        "- Turn **clockwise** to close\n"
        '- Ask <mention url="user://u2">Sam</mention> before <date start="2027-01-15" />\n\n'
        '<toggle heading="h2">\nElectricity\n\n'
        '<table header-row="true">\n<tr>\n<td>Fuse</td>\n<td>Circuit</td>\n</tr>\n'
        "<tr>\n<td>1</td>\n<td>Kitchen</td>\n</tr>\n</table>\n</toggle>\n\n"
        "<columns>\n<column>\n- [x] Food waste: Mondays\n</column>\n"
        "<column>\n- [ ] Paper: every other Thursday\n</column>\n</columns>\n\n"
        "<p />\n\n"
        '<page url="https://www.notion.so/p1">Appliances</page>'
    )
    assert md(page) == (
        "## Water\n\n"
        "> 💡 The main valve is under the sink.\n\n"
        "- Turn **clockwise** to close\n"
        "- Ask @Sam before 2027-01-15\n\n"
        "<details>\n<summary><strong>Electricity</strong></summary>\n\n"
        "| Fuse | Circuit |\n|---|---|\n| 1 | Kitchen |\n\n</details>\n\n"
        "- [x] Food waste: Mondays\n\n"
        "- [ ] Paper: every other Thursday\n\n"
        "&nbsp;\n\n"
        "📄 [Appliances](https://www.notion.so/p1)"
    )


def test_malformed_and_deep_pages_stay_fast() -> None:
    """Unclosed tags are paired in one pass, and very deep nesting degrades to text."""
    assert convert_markdown("<callout>\n" * 20000).markdown == ""
    deep = "<toggle>\nLevel\n\n" * 3000 + "Bottom\n" + "</toggle>\n" * 3000
    assert "Bottom" in convert_markdown(deep).markdown
