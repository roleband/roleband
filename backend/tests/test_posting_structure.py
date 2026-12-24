"""What each line of a posting is, by the way its employer wrote it.

One case per way of writing a heading or a list, shaped after postings that use
it, and beside each the line that looks alike and is not one. Every case goes
through `structure_job_detail`, the way a scan stores a posting, so a connector
that hands the reader the wrong text fails here too.
"""

from __future__ import annotations

import time

import pytest

from tracker.connectors.detail import DETAIL_CONNECTORS, SOURCE_CONNECTORS, structure_job_detail
from tracker.connectors.listing.base import SchemaDriftDetector
from tracker.db.models import Job
from tracker.db.repo import _apply_fields
from tracker.schema import EnrichedJob, LevelBand, LevelConfidence, RawJob, section_words
from tracker.skills.extract import requirements_content_hash


def _read(html: str | None, *, source: str = "workable", payload: object = None, company: str = "acme") -> RawJob:
    job = RawJob(company=company, req_id="1", title="Engineer", url="https://example.test/1", description_html=html)
    structure_job_detail(job, SchemaDriftDetector(source), payload=payload, source=source)
    return job


def _lines(job: RawJob) -> list[tuple[str, str]]:
    """Every line of the posting with its kind; a section's title is a heading."""
    out = []
    for section in job.description_sections:
        texts = [line.strip() for line in section.content.split("\n") if line.strip()]
        assert len(section.lines) == len(texts), section
        out += [("title", section.title), *zip(section.lines, texts, strict=True)]
    return out


def _kinds(html: str, **kwargs) -> dict[str, str]:
    return {text: kind for kind, text in _lines(_read(html, **kwargs))}


LIST = "<ul><li>Own the roadmap.</li><li>Ship every week.</li></ul>"


@pytest.mark.parametrize(
    "heading",
    [
        "<p><strong>Wat ga je doen</strong></p>",
        "<p><b><span style='color:#333'>Wat ga je doen</span></b></p>",
        "<div><strong>Wat ga je doen</strong></div>",
        "<p>Intro line.<br><strong>Wat ga je doen</strong><br></p>",
        "<p><strong>Wat ga je doen<br></strong></p>",
        "<p><strong>Wat ga </strong> <strong>je doen</strong>&nbsp;</p>",
        "<p><span style='font-weight:700'>Wat ga je doen</span></p>",
        "<p><u>Wat ga je doen</u></p>",
        "<p><strong>Wat ga je doen</strong>:</p>",
        "<p>WAT GA JE DOEN</p>",
        "<p>Wat ga je doen:</p>",
        "<p>Wat ga je doen</p>",
    ],
    ids=["bold-p", "bold-span", "bold-div", "bold-br", "br-in-bold", "split-bold", "bold-style",
         "underline", "bold-colon-outside", "capitals", "colon", "above-a-list"],
)
def test_a_heading_over_a_list_however_it_is_marked(heading):
    """No word list knows this phrase, so only the way it is written tells."""
    kinds = _kinds(f"<p>We build bikes for cities, and we build them well.</p>{heading}{LIST}")
    found = {text.rstrip(":").casefold(): kind for text, kind in kinds.items()}
    assert found["wat ga je doen"] == "heading"
    assert kinds["Own the roadmap."] == kinds["Ship every week."] == "item"
    assert kinds["We build bikes for cities, and we build them well."] == "paragraph"


def test_headings_stand_over_prose_as_well_as_over_lists():
    kinds = _kinds(
        "<p><strong>Over ons</strong></p><p>We build bikes for cities.</p>"
        "<p>Benefits</p><p>We pay for your commute.</p>"
    )
    assert kinds["Over ons"] == "heading"
    # No mark at all, but a phrase many employers mark as a heading.
    assert kinds["Benefits"] == "heading"
    assert kinds["We build bikes for cities."] == "paragraph"


@pytest.mark.parametrize(
    "line",
    [
        "<p><strong>We are proud to be an equal opportunity employer and we welcome every applicant.</strong></p>",
        "<p><strong>We work from Berlin, Paris and Madrid, and we welcome every applicant who can be in one of them twice a week</strong></p>",
        "<p><strong>Please apply before the end of the month.</strong></p>",
        "<p><strong>$145,600.00 - $218,400.00 a year</strong></p>",
        "<p><strong>£44,001 - £51,000</strong></p>",
        "<p><a href='https://example.test'><u>Read our privacy notice</u></a></p>",
        "<p><strong>#LI-Remote</strong></p>",
        "<p>Build with <strong>Python</strong> and Go</p><p>We ship weekly, and we mean it.</p>",
        "<p><strong>Location:</strong> Berlin or remote</p>",
        "<p>OR</p>",
        "<p>and the teams around you</p>",
    ],
    ids=["bold-paragraph", "bold-paragraph-unfinished", "bold-sentence", "pay", "pay-pounds", "link", "hashtag", "bold-word",
         "bold-label", "or", "wrapped-prose"],
)
def test_a_line_that_stands_out_and_is_no_heading(line):
    kinds = _kinds(f"<p>Intro.</p>{line}{LIST}")
    assert "heading" not in kinds.values()


def test_a_bold_last_line_heads_nothing():
    assert "heading" not in _kinds(f"{LIST}<p><strong>Apply today</strong></p>").values()


def test_a_whole_paragraph_in_a_heading_tag_is_text_and_an_empty_one_is_nothing():
    prose = (
        "Our corporate offices are in Dublin and we offer a flexible week, with some days "
        "at home and some with the team in the office."
    )
    job = _read(f"<h2>About us</h2><p>We make bikes.</p><h3>{prose}</h3><p>Come by.</p><h2>&nbsp;</h2><p>Bye.</p>")
    assert [section.title for section in job.description_sections] == ["About us"]
    assert ("paragraph", prose) in _lines(job)


def test_a_heading_straight_above_another_keeps_its_words():
    job = _read(f"<h2>What You'll Do</h2><h3>First months</h3>{LIST}<h3>Later</h3><p>You lead.</p><h2>Extras</h2>")
    assert _lines(job) == [
        ("title", "What You'll Do"), ("heading", "First months"),
        ("item", "Own the roadmap."), ("item", "Ship every week."),
        ("title", "Later"), ("paragraph", "You lead."), ("paragraph", "Extras"),
    ]


@pytest.mark.parametrize(
    ("above", "below", "key"),
    [
        ("The details", "Pay &amp; Benefits", "pay_and_benefits"),
        ("Senior Engineer", "Minimum Qualifications", "minimum_qualifications"),
        ("Your profile", "Must have skills", "must_have_skills"),
    ],
)
def test_text_is_found_by_the_heading_it_stands_right_under(above, below, key):
    """Pay and requirements are looked up by section key, so a heading above
    theirs names the section and never takes its key."""
    [section] = _read(f"<h2>{above}</h2><h3>{below}</h3><p>Some words.</p>").description_sections
    assert (section.key, section.title) == (key, above)
    assert section.content.split("\n")[0] == below.replace("&amp;", "&")


def test_a_list_item_in_the_words_of_its_sections_title_stays_an_item():
    job = _read("<h2>Benefits</h2><p>A package.</p><ul><li>Salary</li><li>Benefits</li><li>Pension</li></ul>")
    assert _lines(job) == [
        ("title", "Benefits"), ("paragraph", "A package."),
        ("item", "Salary"), ("item", "Benefits"), ("item", "Pension"),
    ]


@pytest.mark.parametrize("row", ["<table><tr><td>•</td><td>{}</td></tr></table>", "<div>•</div><div>{}</div>"])
def test_a_bullet_in_a_cell_of_its_own_marks_the_line_beside_it(row):
    job = _read("<p>What you do</p>" + "".join(row.format(text) for text in ("Own the roadmap", "Ship weekly")))
    assert _lines(job)[1:] == [
        ("heading", "What you do"), ("item", "•"), ("wrapped", "Own the roadmap"),
        ("item", "•"), ("wrapped", "Ship weekly"),
    ]


def test_a_script_without_spaces_is_measured_by_its_characters():
    prose = "我们是一家快速发展的科技公司，欢迎您的加入，我们期待与您共同成长"
    kinds = _kinds(f"<p><strong>任职资格</strong></p>{LIST}<p><strong>{prose}</strong></p><p>{prose}</p>{LIST}")
    assert (kinds["任职资格"], kinds[prose]) == ("heading", "paragraph")


def test_a_definition_list_keeps_its_terms_apart_from_their_text():
    job = _read("<dl><dt>Tasks</dt><dd>Own it.</dd><dt>Place</dt><dd>Berlin.</dd></dl>")
    assert [text for _, text in _lines(job)[1:]] == ["Tasks", "Own it.", "Place", "Berlin."]


def test_a_hostile_style_takes_no_time():
    started = time.monotonic()
    _read(f"<p style='{'text-decoration' * 20_000}'>Hello there.</p>")
    assert time.monotonic() - started < 2


def test_a_line_a_browser_trims_away_is_not_counted():
    job = _read("<p>One.</p><p>\ufeff\u3000</p><p>Two.</p>")
    assert [section.lines for section in job.description_sections] == [("paragraph", "paragraph")]


def test_prose_paragraphs_never_turn_into_a_list():
    """Three short paragraphs in a row are what a list guessed from the words
    looks like. The source set none, so there is none."""
    kinds = _kinds("<p>We see potential in everyone.</p><p>Offices in Munich and Houston</p><p>Join us</p><p>Bye now</p>")
    assert set(kinds.values()) == {"title", "paragraph"}


def test_a_list_inside_a_list_keeps_its_lines_apart_and_its_depth():
    job = _read(
        "<p><strong>Your profile</strong></p><ul>"
        "<li><strong>Experience:</strong><ul><li>10+ years in consulting</li><li>Matrix companies</li></ul></li>"
        "<li>French and English</li></ul>"
    )
    assert _lines(job)[1:] == [
        ("heading", "Your profile"),
        ("item", "Experience:"), ("subitem", "10+ years in consulting"), ("subitem", "Matrix companies"),
        ("item", "French and English"),
    ]


def test_the_lines_of_one_list_item_stay_one_item():
    job = _read(
        "<ul><li><p><strong>Make content</strong></p><p>Write docs and demos.</p></li>"
        "<li><p>Fully remote</p></li></ul>"
    )
    assert _lines(job)[1:] == [
        ("item", "Make content"), ("continued", "Write docs and demos."), ("item", "Fully remote"),
    ]


def test_a_sentence_the_file_broke_over_two_lines_is_one_line_wrapped():
    job = _read(f"<p>You lead upgrades,\nprojects and success services.</p>{LIST}<p>You report to the CTO.</p>")
    assert _lines(job)[1:3] == [
        ("paragraph", "You lead upgrades,"), ("wrapped", "projects and success services."),
    ]
    assert _lines(job)[-1] == ("paragraph", "You report to the CTO.")


def test_text_pasted_with_a_pages_line_ends_reads_as_its_sentences():
    long = "You own the solution and how it is built, and you work with the delivery"
    job = _read(f"<p>{long}&nbsp;<br>team and its partners.</p><p>{long}<br>Remote work is fine<br>so is Berlin</p>")
    assert [kind for kind, _ in _lines(job)[1:]] == ["paragraph", "wrapped", "paragraph", "continued", "continued"]


def test_a_line_break_keeps_a_paragraph_and_two_breaks_or_a_new_block_part_it():
    job = _read(
        "<p>Acme GmbH<br>Hauptstrasse 1<br><br>We build bikes.</p><p>We ship them.</p>"
        "<p><strong>Over ons</strong><br>We are forty people.</p>"
    )
    assert _lines(job)[1:] == [
        ("paragraph", "Acme GmbH"), ("continued", "Hauptstrasse 1"),
        ("paragraph", "We build bikes."), ("paragraph", "We ship them."),
        ("heading", "Over ons"), ("paragraph", "We are forty people."),
    ]


def test_markup_nested_past_any_reason_still_reads():
    depth = 5000
    kinds = _kinds(f"<p>Hello there.</p>{'<div>' * depth}Deep words{'</div>' * depth}")
    assert kinds["Hello there."] == "paragraph"
    assert "Deep words" in kinds


def test_typed_bullets_are_a_list_and_an_employers_own_word_is_not():
    kinds = _kinds("<p>What you bring</p><p>• Go or Rust</p><p>- Good English</p><p>*nix experience is a plus.</p>")
    assert (kinds["• Go or Rust"], kinds["- Good English"]) == ("item", "item")
    assert kinds["*nix experience is a plus."] == "paragraph"


# --- sources that send fields, escaped markup or plain text ----------------------


def test_escaped_markup_reads_as_the_markup_it_is():
    escaped = f"<p><strong>Wat ga je doen</strong></p>{LIST}".replace("<", "&lt;").replace(">", "&gt;")
    kinds = _kinds(escaped, source="greenhouse")
    assert (kinds["Wat ga je doen"], kinds["Own the roadmap."]) == ("heading", "item")


def test_plain_text_reads_its_headings_from_their_place_and_their_words():
    payload = {
        "description": "We run the workplace.\n\nResponsibilities:\n- Lead the services\n- Pick the vendors\n\nWhy Join Us\nGood people work here, and they stay.",
        "requirement": "Minimum Qualification(s)\n- 5+ years\n- Good judgement\nPreferred Qualifications：\n- Mandarin",
    }
    lines = _lines(_read(None, source="tiktok", payload=payload, company="tiktok"))
    kinds = {text: kind for kind, text in lines}
    for heading in ("Responsibilities:", "Why Join Us", "Minimum Qualification(s)", "Preferred Qualifications："):
        assert kinds[heading] == "heading", heading
    assert kinds["- Pick the vendors"] == kinds["- Mandarin"] == "item"
    assert kinds["Good people work here, and they stay."] == "paragraph"


def test_a_template_heading_with_no_mark_is_its_sources_to_name():
    text = "We build networks for cities.<br/><br/>Key job responsibilities<br/>You own the design.<br/>- Draw it<br/>- Test it"
    payload = {"description": text, "basic_qualifications": "- 5+ years", "preferred_qualifications": "- Go"}
    amazon = {t: k for k, t in _lines(_read(text, source="amazon", payload=payload, company="amazon"))}
    assert amazon["Key job responsibilities"] == "heading"
    other = {t: k for k, t in _lines(_read(text, source="jibe"))}
    assert other["Key job responsibilities"] == "paragraph"


def test_plain_text_with_no_sign_gets_no_kinds():
    """Nothing tells its shape, so the screen reads it from the words."""
    job = _read("First we build the thing.\nThen we test the thing.\nThen we ship it.")
    [section] = job.description_sections
    assert section.lines == ()
    assert "lines" not in section.as_dict()


def test_a_pay_statement_carved_out_of_a_line_leaves_every_line_a_kind():
    job = _read(
        "<p><strong>Total rewards</strong></p><p>We care. The base salary range for this role is "
        "$150,000 - $190,000 per year. Benefits come on top of it, and they start on your first day.</p>"
        "<ul><li>Private health care for you.</li></ul>",
        source="workday",
    )
    lines = _lines(job)
    assert ("title", "Compensation") in lines
    assert ("heading", "Total rewards") in lines
    assert ("item", "Private health care for you.") in lines


_PAYLOADS = {
    "ashby": {"descriptionHtml": "{html}"},
    "eightfold": {"job_description": "{html}"},
    "workday": {"jobDescription": "{html}"},
    "lever": {"description": "<p>Hello.</p>", "lists": [], "additional": "{html}"},
    "atlassian": {"overview": "<p>Hello.</p>", "responsibilities": "{html}"},
    "tiktok": {"description": "{html}"},
    "greenhouse": None,
}


def test_every_source_with_its_own_connector_has_a_payload_case():
    assert set(_PAYLOADS) == set(SOURCE_CONNECTORS) - {"google"}, (
        "a new source needs a case below, or its text may never reach the reader"
    )


@pytest.mark.parametrize("source", sorted(_PAYLOADS))
def test_every_source_hands_the_reader_its_text(source):
    """A connector that reads its sections from a payload must name the same
    fields to the reader. One that does not falls back to guessing, silently."""
    html = f"<p><strong>Wat ga je doen</strong></p>{LIST}"
    template = _PAYLOADS[source]
    payload = template and {
        key: value.format(html=html) if isinstance(value, str) else value for key, value in template.items()
    }
    kinds = _kinds(html if payload is None else None, source=source, payload=payload)
    # Eightfold's own rule makes a bold line the title of a section.
    assert kinds["Wat ga je doen"] == ("title" if source == "eightfold" else "heading")
    assert kinds["Own the roadmap."] == "item"


def test_google_and_the_companies_with_a_connector_of_their_own():
    html = f"<h3>About the job</h3><p>Lead.</p><p><b>Wat ga je doen</b></p>{LIST}<h3>Responsibilities</h3>{LIST}"
    for company in sorted(set(DETAIL_CONNECTORS) - {"apple", "amazon"}):
        kinds = _kinds(html, source="", company=company)
        assert kinds["Wat ga je doen"] in ("heading", "title"), company
        assert kinds["Own the roadmap."] == "item", company


# --- the kinds change nothing that reads the words ---------------------------------


def test_the_stored_words_and_the_skills_hash_do_not_move_with_the_kinds():
    job = _read(f"<p><strong>Wat ga je doen</strong></p>{LIST}")
    stored = [section.as_dict() for section in job.description_sections]
    words = [{"key": s.key, "title": s.title, "content": s.content} for s in job.description_sections]
    assert stored != words
    assert section_words(stored) == words
    assert requirements_content_hash("Engineer", stored) == requirements_content_hash("Engineer", words)


def test_a_scan_stores_the_kinds_with_the_text():
    job = Job()
    _apply_fields(job, EnrichedJob(
        raw=_read(f"<p><strong>Wat ga je doen</strong></p>{LIST}"), location_groups=[],
        level_band=LevelBand.SENIOR, level_confidence=LevelConfidence.CONFIRMED, family="swe",
    ))
    assert job.description_sections[0]["lines"] == ["heading", "item", "item"]
