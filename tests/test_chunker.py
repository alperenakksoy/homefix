from homefix.ingestion.chunker import chunk_blocks, find_error_codes
from homefix.schemas import Block

BB = (0, 0, 1, 1)


def test_error_codes_extracted():
    assert find_error_codes("Display shows E18 or F-03, not hello") == ["E18", "F03"]
    # Bosch writes E:24; the user may type E24 or E-24: all must match
    assert find_error_codes("E:24") == find_error_codes("E-24") == find_error_codes("E24") == ["E24"]


def test_heading_splits_sections_and_table_stays_whole():
    blocks = [
        Block(1, BB, "Troubleshooting", "heading"),
        Block(1, BB, "If the machine will not drain, check the filter.", "paragraph"),
        Block(2, BB, "Code | Cause\nE18 | Drain pump blocked", "table"),
        Block(2, BB, "Cleaning", "heading"),
        Block(2, BB, "Wipe the drum monthly.", "paragraph"),
    ]
    chunks = chunk_blocks(blocks, "m1")
    kinds = [c.kind for c in chunks]
    assert kinds == ["paragraph", "table", "paragraph"]
    assert chunks[1].error_codes == ["E18"]
    assert chunks[0].section_path == ["Troubleshooting"]
    assert chunks[2].section_path[-1] == "Cleaning"


def test_figure_bound_to_caption():
    blocks = [Block(3, BB, "", "figure"), Block(3, BB, "Figure 4: Drain pump location", "caption")]
    (c,) = chunk_blocks(blocks, "m1")
    assert c.kind == "figure" and "Drain pump" in c.text


def test_long_paragraph_is_split_with_overlap():
    blocks = [Block(1, BB, " ".join(f"w{i}" for i in range(500)), "paragraph")]
    chunks = chunk_blocks(blocks, "m1", max_words=200, overlap_words=20)
    assert len(chunks) == 3
    assert chunks[0].text.split()[-20:] == chunks[1].text.split()[:20]
