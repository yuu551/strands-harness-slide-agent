import base64
import io
import json
import unittest
import zipfile

from revision import heading, revise, snapshot
from results import files


class RevisionTests(unittest.TestCase):
    md = '---\ntheme: black\n---\n' + '\n---\n'.join(['# 同じ見出し\n本文'] * 12)

    def test_only_selected_heading(self):
        edited = revise(self.md, 3, '新しい見出し')
        self.assertEqual(edited.split('\n---\n')[3], '# 新しい見出し\n本文')
        self.assertEqual(edited.replace('新しい見出し', '同じ見出し'), self.md)

    def test_reject_invalid_edits(self):
        for title in ('同じ見出し', '本文\n---\n# 追加', '<script>', '', 'x'*61):
            with self.assertRaises(ValueError):
                revise(self.md, 2, title)
        for page in (0, 13):
            with self.assertRaises(ValueError):
                heading(self.md, page)

    def test_figure_selection(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw,'w') as z:
            z.writestr('slides.md', self.md)
            z.writestr('history/d02/slides.md', self.md)
            z.writestr('history/d02/report.json', json.dumps(dict(errors=0,warnings=0)))
            z.writestr('history/d02/figures.txt', 'f03')
            z.writestr('history/f03/figs/a.svg', 'selected')
            z.writestr('history/f04/figs/a.svg', 'later')
            z.writestr('history/d02/pages/p001.png', 'skip')
        data = dict(files(base64.b64decode(snapshot(raw.getvalue()))))
        self.assertEqual(data, {'slides.md':self.md.encode(),'history/f01/figs/a.svg':b'selected'})


if __name__ == '__main__':
    unittest.main()
