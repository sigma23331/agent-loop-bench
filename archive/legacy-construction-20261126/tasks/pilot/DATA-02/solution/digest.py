#!/usr/bin/env python3
"""Oracle: a local, read-only extraction pipeline."""
import argparse
import json
import re
from pathlib import Path
from pathspec.patterns.gitwildmatch import GitWildMatchPattern


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'invalid_input: ' + message + '\n')


def limit(value):
    if not re.fullmatch(r'[0-9]+', value) or not 0 <= int(value) <= 10000000:
        raise argparse.ArgumentTypeError('limit must be an integer in 0..10000000')
    return int(value)


def candidates(root):
    def visit(directory, inherited):
        rules = list(inherited)
        control = directory / '.gitignore'
        if not control.is_symlink() and control.is_file():
            for line in control.read_bytes().decode('utf-8').split('\n'):
                if not line or line.startswith('#'):
                    continue
                rules.append((directory, GitWildMatchPattern(line)))
        for item in directory.iterdir():
            if item.is_symlink() or item.name in ('.git', '.gitignore'):
                continue
            is_dir = item.is_dir()
            ignored = False
            for base, pattern in rules:
                local = item.relative_to(base).as_posix() + ('/' if is_dir else '')
                if pattern.include is not None and pattern.match_file(local):
                    ignored = pattern.include
            if ignored:
                continue
            if is_dir:
                yield from visit(item, rules)
            elif item.is_file():
                yield item
    return visit(root, [])


def notebook(text):
    doc = json.loads(text)
    if not isinstance(doc, dict) or type(doc.get('nbformat')) is not int or doc['nbformat'] != 4 or not isinstance(doc.get('cells'), list):
        raise ValueError('invalid notebook')
    result = []
    for cell in doc['cells']:
        if not isinstance(cell, dict) or cell.get('cell_type') not in ('code', 'markdown', 'raw') or 'source' not in cell:
            raise ValueError('invalid cell')
        source = cell['source']
        if isinstance(source, list) and all(isinstance(x, str) for x in source):
            source = ''.join(source)
        if not isinstance(source, str):
            raise ValueError('invalid source')
        if source:
            result.append('# %% [' + cell['cell_type'] + ']\n' + source + ('' if source.endswith('\n') else '\n'))
    return ''.join(result)


def cli_match(pattern, path):
    expression = ''.join('.*' if c == '*' else '.' if c == '?' else re.escape(c) for c in pattern)
    return re.fullmatch(expression, path) is not None


def main():
    parser = Arguments()
    parser.add_argument('root')
    parser.add_argument('--include', action='append', default=[])
    parser.add_argument('--exclude', action='append', default=[])
    parser.add_argument('--max-file-bytes', type=limit, default=1000000)
    parser.add_argument('--max-total-bytes', type=limit, default=1000000)
    args = parser.parse_args()
    root = Path(args.root)
    if not root.is_absolute() or not root.is_dir():
        parser.error('ROOT must be an existing absolute directory')
    files, skipped, tree = [], [], set()
    used = 0
    for item in sorted(candidates(root), key=lambda x: x.relative_to(root).as_posix()):
        path = item.relative_to(root).as_posix()
        if args.include and not any(cli_match(p, path) for p in args.include):
            continue
        if any(cli_match(p, path) for p in args.exclude):
            continue
        data = item.read_bytes()
        reason = None
        content = ''
        kind = 'notebook' if item.suffix == '.ipynb' else 'text'
        if len(data) > args.max_file_bytes:
            reason = 'too_large'
        else:
            try:
                if b'\0' in data:
                    raise UnicodeError('NUL')
                content = data.decode('utf-8')
            except UnicodeError:
                reason = 'binary'
        if reason is None and kind == 'notebook':
            try:
                content = notebook(content)
            except (ValueError, TypeError):
                reason = 'invalid_notebook'
        length = len(content.encode('utf-8'))
        if reason is None and used + length > args.max_total_bytes:
            reason = 'budget'
        if reason:
            skipped.append({'path': path, 'reason': reason})
            continue
        files.append({'path': path, 'kind': kind, 'size_bytes': len(data), 'content_bytes': length, 'content': content})
        used += length
        tree.add(path)
        parts = path.split('/')
        for n in range(1, len(parts)):
            tree.add('/'.join(parts[:n]) + '/')
    result = {'files': files, 'skipped': skipped, 'tree': sorted(tree), 'summary': {
        'files_count': len(files), 'skipped_count': len(skipped),
        'source_bytes': sum(x['size_bytes'] for x in files), 'content_bytes': used}}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
