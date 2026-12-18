from app import frontmatter, grounding


def block(i, text, x, y, width=90, height=11):
    return {"ordinal": i, "text": text, "bbox": [x, y, x + width, y + height], "kind": "paragraph"}


def test_geometric_header_boundaries_and_missing_affiliations():
    rows = [
        block(0, "A scientific example", 150, 75, 245),
        block(1, "Ana Smith", 100, 120),
        block(2, "North University\na@example.org", 93, 132, 108),
        block(3, "Abstract", 238, 260),
        block(4, "Benjamin Elliot", 340, 120),
        block(5, "An example study of archives.", 100, 280, 360),
        block(6, "1\nIntroduction", 80, 340),
        block(7, "Our unrelated research is done at West University.", 70, 390, 440),
    ]
    data = frontmatter.layout(rows, rows[0]["text"])
    assert data["abstract"] == "An example study of archives."
    assert data["affiliations"] == ["North University"]
    assert data["byline"][0]["anchor_ordinals"] == [1, 2]
    assert data["byline"][1]["affiliations"] == []


def test_multi_affiliation_and_numbered_markers():
    rows = [
        block(0, "Tom Stone†‡, and Ana Jones†", 100, 110, 270),
        block(1, "†University of Letters; ‡University of Digits", 100, 143, 280),
        block(2, "Abstract", 245, 220),
    ]
    people = frontmatter.layout(rows, "A comparative project")["byline"]
    assert [len(person["affiliations"]) for person in people] == [2, 1]
    rows[0]["text"] = "Tom Stone * 1 Ana Jones * 1"
    rows[1]["text"] = "1OpenAI"
    assert all(
        p["affiliations"] == ["OpenAI"] for p in frontmatter.layout(rows, "A comparative project")["byline"]
    )


def test_identical_claims_on_different_sources_are_not_merged():
    claims = [
        {"doc_id": id_, "claim": "使用相同的优化器 [1]。", "status": "anchored"} for id_ in ("a", "b", "a")
    ]
    assert len(grounding.coalesce(claims)) == 2


def test_split_abstract_does_not_end_at_the_first_chunk_boundary():
    rows = [
        block(0, "ABSTRACT\nWe measured the value:", 40, 150, 480),
        block(1, "r = 9 ± 1 Hz.", 40, 150, 480),
        block(2, "Key words. frequencies, trials", 40, 230, 480),
    ]
    assert frontmatter.extract_abstract(rows) == "We measured the value: r = 9 ± 1 Hz."
    assert rows[0]["text"].endswith(":")
