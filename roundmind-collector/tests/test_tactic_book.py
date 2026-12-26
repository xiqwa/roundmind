"""Keep the collector's tactic book identical to the one shipped in awareness.py.

`awareness.py` is the authoring place for the "战术库 · 图鉴" wording; the
collector keeps a copy in `collector/tactic_book.py` so the analysis side can name
phases without importing a CLI script. If someone edits one and not the other,
this test fails.
"""
import importlib.util
from pathlib import Path

import pytest

from collector import tactic_book

AWARENESS = Path(__file__).resolve().parents[1] / 'awareness.py'


def load_awareness_book():
    if not AWARENESS.is_file():
        pytest.skip('awareness.py is not present in this checkout')
    pytest.importorskip('demoparser2')
    spec = importlib.util.spec_from_file_location('roundmind_awareness', AWARENESS)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:              # pragma: no cover - import-time failure
        pytest.skip(f'awareness.py could not be imported: {exc}')
    return module.BOOK


def test_book_matches_the_shipped_catalogue():
    book = load_awareness_book()
    assert len(book) == len(tactic_book.BOOK)

    for shipped, ours in zip(book, tactic_book.BOOK):
        family, label, short, meaning, limit = shipped[:5]
        assert ours['family'] == family
        assert ours['label'] == label
        assert ours['short'] == short
        assert ours['meaning'] == meaning
        assert ours['limit'] == limit


def test_book_shape_and_helpers():
    assert len(tactic_book.BOOK) == 14
    assert set(tactic_book.FAMILIES) == {row['family'] for row in tactic_book.BOOK}
    assert tactic_book.entry('夹 B')['short'] == 'B split'
    assert tactic_book.entry('不存在的战术') is None
    assert tactic_book.labels('防守') == ['分区防守', '重防一侧', '补位与换防', '回防']
    # Every entry has to be usable as a label and as an explanation.
    for row in tactic_book.BOOK:
        assert row['label'] and row['meaning'] and row['limit']
