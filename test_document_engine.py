"""Network-free tests of single-document discovery."""
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import document_engine as docs

META = '<meta content="true" name="octolytics-dimension-repository_public">'
SHEET = 'https://docs.google.com/spreadsheets/d/0123456789abCDef-ghij_KL/edit?usp=sharing#gid=4'
TITLE = '<meta property="og:title" content="示例表格">'


class DocumentTests(unittest.TestCase):
    def test_arxiv_link(self):
        for ident in ('1706.03762', '1001.1234v3', 'math.GT/0309136v1'):
            with self.subTest(ident=ident):
                meta = f'<meta name="citation_pdf_url" content="/pdf/{ident}">'
                rows = docs.collect(f'https://arxiv.org/abs/{ident}?from=link', meta + meta)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['url'], f'https://arxiv.org/pdf/{ident}')
                self.assertEqual(rows[0]['name'], ident.replace('/', '-') + '.pdf')

    def test_arxiv_mismatch_or_no_pdf(self):
        for target in ('', 'https://unknown.test/f.pdf', '/pdf/1101.1234', '/pdf/1706.03762?token=xyz'):
            link = 'https://arxiv.org/abs/1706.03762'
            self.assertEqual(docs.collect(link, f'<meta name="citation_pdf_url" content="{target}">'), [])

    def test_github_raw_name(self):
        root = 'https://github.com/owner/example/blob/'
        row, = docs.collect(root + 'feature/pdf/书%20名.pdf?plain=1#L2', META)
        self.assertEqual(row['url'], 'https://raw.githubusercontent.com/owner/example/feature/pdf/%E4%B9%A6%20%E5%90%8D.pdf')
        self.assertEqual((row['kind'],row['name']), ('document','书 名.pdf'))
        self.assertEqual(docs.collect(root + 'main/pic.png', META)[0]['kind'], 'image')

    def test_reject_private_or_invalid_file(self):
        link = 'https://github.com/a/b/blob/main/test.md'
        for body in ('', META.replace('true', 'false'), '<body>' + META):
            self.assertEqual(docs.collect(link, body), [])
        for path in ('main/', '../x.txt', 'main/%2e%2e/x.pdf', 'a/%2fpath.pdf',
                     'main/a.exe', 'main/a.exe%3Ffilename=x.pdf', 'main/%FF.md', 'main/x%5Cfile.pdf'):
            self.assertEqual(docs.collect('https://github.com/a/b/blob/' + path, META), [])

    def test_only_expected_hosts_and_paths(self):
        with patch.object(docs, '_check_export') as probe:
            for link in (
                SHEET.replace('https:', 'http:'), SHEET.replace('docs.', 'other.'),
                SHEET.replace('.com/', '.com.other/'), SHEET.replace('.com/', '.com:8080/'),
                SHEET.replace('docs.', 'user@docs.'), SHEET.replace('docs.', 'do\ncs.'),
                SHEET.replace('/edit', '/export'), SHEET.replace('/d/', '/d/e/'),
                'https://drive.google.com/drive/folders/abcdef', 'https://github.com/a/b/tree/main'):
                self.assertEqual(docs.collect(link, TITLE + META), [])
            self.assertEqual(docs.collect(SHEET, '<title>Sign in</title>'), [])
            probe.assert_not_called()

    def test_accepted_google_exports(self):
        for service, ext in docs._OFFICE.items():
            link = SHEET.replace('spreadsheets', service)
            with patch.object(docs, '_check_export', side_effect=lambda x: x):
                candidates = docs.collect(link, TITLE)
            self.assertEqual([c[1] for c in candidates], [ext,'pdf'])
            self.assertEqual(len(set(c[0] for c in candidates)), 2)
            for url, fmt, title in candidates:
                suffix = '/export/' if service == 'presentation' else '/export?format='
                self.assertEqual(url, link.split('/edit')[0] + suffix + fmt)
                self.assertEqual(title, '示例表格')

    def test_skip_failed_access_or_bad_mime(self):
        @contextmanager
        def response(link, source, method, timeout):
            self.assertEqual(method, 'HEAD')
            if link.endswith('xlsx'):
                raise OSError('network unavailable')
            yield SimpleNamespace(url=SimpleNamespace(scheme='https', host=host), mime=mime)
        fake = SimpleNamespace(opened=response, Problem=ValueError, head_type=lambda r:r.mime,
                               httpx=SimpleNamespace(HTTPError=ValueError, InvalidURL=ValueError),
                               safe_name=lambda s:s, size_of=lambda r:100)
        with patch.dict('sys.modules', resources=fake):
            for host, mime in [('accounts.google.com','text/html'), ('evil.test','application/pdf'),
                               ('docs.google.com','text/html')]:
                self.assertEqual(docs.collect(SHEET, TITLE), [])
            host, mime = 'doc-ab.googleusercontent.com', 'application/pdf'
            row, = docs.collect(SHEET, TITLE)
            self.assertEqual(row['name'], '示例表格.pdf')
            self.assertTrue(row['url'].endswith('/export?format=pdf'))


if __name__ == '__main__':
    unittest.main()
