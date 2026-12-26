"""Visual theme: the online pages use the ink/volt tokens of the training page.

The chosen direction is the offline 「对比与训练」 template
(``awareness_template.html``): ink backgrounds, bone text, volt accent, T amber
and CT blue.  These checks only lock the palette tokens; behaviour is covered
by the existing suites.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLLECTOR = ROOT / 'collector'
TEMPLATE = ROOT / 'awareness_template.html'

PAGES = ('workspace.css', 'tactics.html', 'awareness.html', 'practice.html')
OLD_ACCENTS = ('#c4edaa', '#abe2d1', '#4fd1c5', '#5eead4', '#4fd6bd')


def _css(name: str) -> str:
    return (COLLECTOR / name).read_text(encoding='utf-8').lower()


def test_template_carries_the_reference_tokens():
    template = TEMPLATE.read_text(encoding='utf-8').lower()
    for token in ('#d8f24b', '#f0eadd', '#f4a63a', '#62aaf4', '#0d0f13', '#14171d'):
        assert token in template, token


def test_all_online_pages_use_the_six_theme():
    for name in PAGES:
        css = _css(name)
        assert '#d8f24b' in css, f'{name}: missing volt accent'
        assert '#f0eadd' in css, f'{name}: missing bone text token'
        assert 'repeating-linear-gradient' in css, f'{name}: missing shared grid background'
        for old in OLD_ACCENTS:
            assert old not in css, f'{name}: old accent {old} still present'


def test_workbench_tokens_match_the_reference_values():
    css = _css('workspace.css')
    for value in ('--bg: #0d0f13', '--rail: #07080a', '--panel: #14171d', '--panel2: #1b1f27',
                  '--line: #2a2f3a', '--text: #f0eadd', '--muted: #959aa6', '--mint: #d8f24b',
                  '--danger: #ff5c3c'):
        assert value in css, value
