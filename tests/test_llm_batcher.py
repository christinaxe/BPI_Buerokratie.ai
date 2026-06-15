from buerokratie.deterministic import FieldForLLM
from buerokratie.llm import batcher


def _f(field_id: str) -> FieldForLLM:
    return FieldForLLM(
        doc_id="passport",
        doc_label="Passport",
        field_id=field_id,
        field_label=field_id.replace("_", " ").title(),
        value="x",
        expected_pattern=None,
        notes=None,
    )


def test_batches_in_fives_by_default():
    fields = [_f(f"f{i}") for i in range(13)]
    batches = list(batcher.batch_fields(fields))
    assert [len(b) for b in batches] == [5, 5, 3]


def test_empty_input_yields_no_batches():
    assert list(batcher.batch_fields([])) == []


def test_small_batch_is_within_budget():
    batch = [_f(f"f{i}") for i in range(5)]
    assert batcher.is_within_budget(batch)
