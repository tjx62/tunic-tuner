"""Copy docs/ into a checkout of the GitHub Wiki, rewriting links for the wiki.

docs/ is the source of truth; .github/workflows/wiki.yml runs this when docs/ changes on main.
In docs/, pages link to each other as `Page.md` and to repo files as `../path`, which works when
browsing the repo. In the wiki a page is `Page`, and repo files are not there, so:
  [x](Page.md#a)  -> [x](Page#a)                                   (Page.md is a page in docs/)
  [x](../bridge/core.py) -> [x](https://github.com/OWNER/REPO/blob/BRANCH/bridge/core.py)
  ![x](images/a.png) -> ![x](https://raw.githubusercontent.com/OWNER/REPO/BRANCH/docs/images/a.png)
Every top-level .md file in the wiki checkout is replaced, so pages removed from docs/ go too.

    python tools/sync_wiki.py DOCS_DIR WIKI_DIR OWNER/REPO [--branch main]
"""
import argparse
import os
import re
import sys

LINK = re.compile(r'\]\(([^)\s]+)\)')


def rewrite(text, pages, repo, branch='main'):
    """`text` with its links rewritten for the wiki. `pages`: the .md file names in docs/."""
    def fix(m):
        target = m.group(1)
        path, sep, anchor = target.partition('#')
        if path in pages:
            return '](' + path[:-3] + sep + anchor + ')'
        if path.startswith('../'):
            return '](https://github.com/%s/blob/%s/%s%s%s)' % (repo, branch, path[3:], sep, anchor)
        if path.startswith('images/'):   # pictures are not copied into the wiki; serve them from the repo
            return '](https://raw.githubusercontent.com/%s/%s/docs/%s%s%s)' % (repo, branch, path, sep, anchor)
        return m.group(0)
    return LINK.sub(fix, text)


def sync(docs, wiki, repo, branch='main'):
    """Writes the wiki pages; returns their names."""
    pages = sorted(f for f in os.listdir(docs) if f.endswith('.md'))
    for f in os.listdir(wiki):
        if f.endswith('.md') and os.path.isfile(os.path.join(wiki, f)):
            os.remove(os.path.join(wiki, f))
    for f in pages:
        with open(os.path.join(docs, f), encoding='utf-8') as src:
            text = src.read()
        with open(os.path.join(wiki, f), 'w', encoding='utf-8', newline='\n') as dst:
            dst.write(rewrite(text, set(pages), repo, branch))
    return pages


def main(argv=None):
    p = argparse.ArgumentParser(description='Copy docs/ into a GitHub Wiki checkout.')
    p.add_argument('docs')
    p.add_argument('wiki')
    p.add_argument('repo', help='OWNER/REPO, for links to repo files')
    p.add_argument('--branch', default='main')
    a = p.parse_args(argv)
    for page in sync(a.docs, a.wiki, a.repo, a.branch):
        print(page)
    return 0


if __name__ == '__main__':
    sys.exit(main())
