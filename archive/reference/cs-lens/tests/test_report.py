import copy
import json
import tempfile
import unittest
from pathlib import Path

from cslens.report import write_report

ROOT = Path(__file__).resolve().parents[1]


class ReportTests(unittest.TestCase):
    def test_offline_report_escapes_names_and_links_evidence(self):
        data = json.loads((ROOT / 'out/test_demo/analysis.json').read_text(encoding='utf-8'))
        data = copy.deepcopy(data)
        data['players'][0]['name'] = '<script>alert(1)</script>'
        with tempfile.TemporaryDirectory() as tmp:
            image = ROOT / 'out/test_demo/heatmaps/team_A_T.png'
            maps = {'team_A_T': image} if image.exists() else {}
            result = write_report(data, Path(tmp) / 'report.html', maps).read_text(encoding='utf-8')
            self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', result)
            self.assertNotIn('<script>', result)
            self.assertIn('href="#round-', result)
            self.assertNotIn('<script src=', result)
            if maps:
                self.assertIn('data:image/png;base64,', result)

    def test_invalid_selection_does_not_create_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'report.html'
            with self.assertRaises(ValueError):
                write_report(ROOT / 'out/test_demo/analysis.json', path, player='missing-player')
            self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main()
