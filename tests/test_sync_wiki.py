import os
import re
import tempfile
import unittest

from tools.sync_wiki import rewrite, sync

PAGES = {'Home.md', 'RetroArch.md'}


class Rewrite(unittest.TestCase):
    def r(self, text):
        return rewrite(text, PAGES, 'me/repo')

    def test_page_links_lose_md(self):
        self.assertEqual(self.r('[a](RetroArch.md)'), '[a](RetroArch)')
        self.assertEqual(self.r('[a](RetroArch.md#supported-n64-builds)'), '[a](RetroArch#supported-n64-builds)')

    def test_repo_files_become_github_links(self):
        self.assertEqual(self.r('[a](../bridge/core.py)'), '[a](https://github.com/me/repo/blob/main/bridge/core.py)')
        self.assertEqual(self.r('[a](../app/README.md#run)'), '[a](https://github.com/me/repo/blob/main/app/README.md#run)')
        self.assertEqual(rewrite('[a](../x)', PAGES, 'me/repo', 'dev'), '[a](https://github.com/me/repo/blob/dev/x)')

    def test_images_are_served_from_the_repo(self):
        self.assertEqual(self.r('![a](images/hero.png)'),
                         '![a](https://raw.githubusercontent.com/me/repo/main/docs/images/hero.png)')
        self.assertEqual(rewrite('![a](images/x.gif)', PAGES, 'me/repo', 'dev'),
                         '![a](https://raw.githubusercontent.com/me/repo/dev/docs/images/x.gif)')

    def test_every_image_a_doc_shows_exists(self):
        root = os.path.join(os.path.dirname(__file__), '..')
        docs = os.path.join(root, 'docs')
        files = [os.path.join(docs, f) for f in os.listdir(docs) if f.endswith('.md')] + [os.path.join(root, 'README.md')]
        for path in files:
            with open(path, encoding='utf-8') as f:
                for target in re.findall(r'!\[[^\]]*\]\(([^)\s]+)\)', f.read()):
                    if not target.startswith('http'):
                        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(path), target)), (path, target))

    def test_other_links_unchanged(self):
        for t in ('[a](https://example.com/x.md)', '[a](#local)', '[a](Missing.md)', '`](not a link`'):
            self.assertEqual(self.r(t), t)

    def test_several_links_on_one_line(self):
        self.assertEqual(self.r('[a](Home.md) and [b](../SECURITY.md)'),
                         '[a](Home) and [b](https://github.com/me/repo/blob/main/SECURITY.md)')


class Sync(unittest.TestCase):
    def test_replaces_pages_and_keeps_other_files(self):
        with tempfile.TemporaryDirectory() as docs, tempfile.TemporaryDirectory() as wiki:
            with open(os.path.join(docs, 'Home.md'), 'w') as f:
                f.write('[r](RetroArch.md)\n')
            with open(os.path.join(docs, 'RetroArch.md'), 'w') as f:
                f.write('# RetroArch\n')
            with open(os.path.join(docs, 'notes.txt'), 'w') as f:
                f.write('not a page')
            with open(os.path.join(wiki, 'Old-page.md'), 'w') as f:
                f.write('gone')
            os.mkdir(os.path.join(wiki, '.git'))
            self.assertEqual(sync(docs, wiki, 'me/repo'), ['Home.md', 'RetroArch.md'])
            self.assertEqual(sorted(os.listdir(wiki)), ['.git', 'Home.md', 'RetroArch.md'])
            with open(os.path.join(wiki, 'Home.md')) as f:
                self.assertEqual(f.read(), '[r](RetroArch)\n')


if __name__ == '__main__':
    unittest.main()
