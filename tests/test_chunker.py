from homefix.ingestion.chunker import chunk_blocks, find_error_codes, split_sentences
from homefix.schemas import Block
from homefix.tokens import count_tokens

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


def test_long_run_on_text_is_split_by_tokens_with_overlap():
    blocks = [Block(1, BB, " ".join(f"w{i}" for i in range(500)), "paragraph")]
    chunks = chunk_blocks(blocks, "m1", max_tokens=200, overlap_tokens=20)
    assert len(chunks) > 1
    assert all(count_tokens(c.text) <= 200 for c in chunks)
    # consecutive chunks overlap, and no word is lost
    assert chunks[1].text.split()[0] in chunks[0].text.split()
    assert {w for c in chunks for w in c.text.split()} == {f"w{i}" for i in range(500)}


def test_chunks_end_at_sentence_boundaries():
    text = " ".join(f"Sentence number {i} says to check the drain filter." for i in range(60))
    chunks = chunk_blocks([Block(1, BB, text, "paragraph")], "m1", max_tokens=100, overlap_tokens=15)
    assert len(chunks) > 1
    assert all(c.text.endswith("filter.") and c.text.startswith("Sentence") for c in chunks)
    assert all(count_tokens(c.text) <= 100 for c in chunks)


def test_split_sentences_handles_manual_numbering_and_bullets():
    s = split_sentences("Appliance is calcified. 1. Descale the appliance. 2. Run a cycle. ▶Rearrange the dishes")
    assert s == ["Appliance is calcified.", "1. Descale the appliance.", "2. Run a cycle.", "▶Rearrange the dishes"]


def test_pdf_line_wraps_are_unwrapped():
    (c,) = chunk_blocks([Block(1, BB, "Please read the elimi-\nnating issues\nsection first.", "paragraph")], "m1")
    assert c.text == "Please read the eliminating issues section first."
