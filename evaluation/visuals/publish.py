"""Attach the saved-run inspector without changing frozen results or the PDF."""
from pathlib import Path
import re
import shutil

HEAD = '<link rel="stylesheet" href="visualizations/inspector.css"><script src="visualizations/manifest.js" defer></script><script src="visualizations/inspector.js" defer></script>'


def publish(root):
    root = Path(root)
    if not (root / 'visualizations/manifest.js').is_file():
        return
    for name in ('inspector.js', 'inspector.css'):
        shutil.copyfile(Path(__file__).parent / 'static' / name, root / 'visualizations' / name)
    for name in ('index.html', 'benchmark.html'):
        path = root / name
        if not path.is_file():
            continue
        html = path.read_text()
        if 'src="visualizations/inspector.js"' not in html:
            html = html.replace('</title>', '</title>' + HEAD, 1)
        def identify(match):
            block = match.group(0)
            if 'data-case-path=' in block:
                return block
            link = re.search(r'href="([^"<>]+?)/verification\.json"', block)
            return block.replace('<details ', '<details data-case-path="' + link[1] + '" ', 1) if link else block
        html = re.sub(r'<details data-host=[\s\S]*?</details>', identify, html)
        html = html.replace("document.querySelectorAll('details').forEach", "document.querySelectorAll('details[data-host][data-scale][data-pass]').forEach")
        path.write_text(html)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', help='Published benchmark directory')
    publish(parser.parse_args().root)
