"""Deck metadata: frame page ranges, source lines and overflow pages, from a build's .nav, log and sources (notes/006).

Pure helpers; a build calls `frame_table` after a real compile and stores the result in the build metadata.
"""
import re
from pathlib import PurePosixPath

NAV_FRAME = re.compile(r'\\beamer@framepages\s*\{(\d+)\}\s*\{(\d+)\}')
BEGIN_FRAME = re.compile(r'\\begin\{frame\}')
FRAME_OR_INPUT = re.compile(r'\\begin\{frame\}|\\(?:input|include)\s*\{([^{}]*)\}')
OVERLAY_OPTIONS = re.compile(r'[ \t]*(?:<[^>]*>)?(?:[ \t]*\[[^\]]*\])*[ \t]*\{')
FRAMETITLE = re.compile(r'\\frametitle\s*(?:<[^>]*>)?\s*(?:\[[^\]]*\])?\s*\{')
LOG_EVENT = re.compile(r'(Overfull \\vbox|Package foliodeck Warning: placed box leaves the slide)|\[(\d+)(?![\d\w])')
WRAP = 79  # TeX breaks log lines at 79 characters


def frame_pages(nav):
    """(first, last) page of each frame, in `.nav` order."""
    return [(int(a), int(b)) for a, b in NAV_FRAME.findall(nav)]


def _uncomment(line):
    """`line` up to its first unescaped `%` (`\\%` is a percent sign, `\\\\%` is a comment)."""
    i = 0
    while i < len(line):
        if line[i] == '\\':
            i += 2
            continue
        if line[i] == '%':
            return line[:i]
        i += 1
    return line


def _group(text, start):
    """The brace group opening at text[start], without its braces, or None when unbalanced."""
    depth, i = 0, start
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 2
            continue
        depth += (c == '{') - (c == '}')
        if depth == 0:
            return ' '.join(text[start + 1:i].split())
        i += 1
    return None


def frame_label(text, start):
    """The `label` option of the frame whose `\\begin{frame}` ends at `start`, or ''.

    Reads each `[...]` group after optional spaces and an overlay `<...>` (a default overlay `[<+->]` is a group of
    its own); options split on commas outside braces."""
    i, n = start, len(text)
    while i < n and text[i].isspace():
        i += 1
    if i < n and text[i] == '<':
        close = text.find('>', i)
        if close < 0:
            return ''
        i = close + 1
    while True:
        while i < n and text[i].isspace():
            i += 1
        if i >= n or text[i] != '[':
            return ''
        depth, items, cur = 0, [], []
        for j in range(i + 1, n):
            ch = text[j]
            if depth == 0 and ch == ']':
                break
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
            if ch == ',' and depth == 0:
                items.append(''.join(cur))
                cur = []
            else:
                cur.append(ch)
        else:
            return ''
        items.append(''.join(cur))
        for item in items:
            key, eq, value = item.partition('=')
            if eq and key.strip() == 'label':
                value = value.strip()
                if len(value) >= 2 and value[0] == '{' and value[-1] == '}':
                    value = value[1:-1].strip()
                return value
        i = j + 1


def _file_frames(name, text):
    """{'file', 'line', 'title', 'label'} for each `\\begin{frame}` in one file's uncommented `text`, in order."""
    out = []
    starts = [m for m in BEGIN_FRAME.finditer(text)]
    for k, m in enumerate(starts):
        title = ''
        opts = OVERLAY_OPTIONS.match(text, m.end())
        if opts:
            title = _group(text, opts.end() - 1) or ''
        else:
            end = starts[k + 1].start() if k + 1 < len(starts) else len(text)
            ft = FRAMETITLE.search(text, m.end(), end)
            if ft:
                title = _group(text, ft.end() - 1) or ''
        out.append({'file': name, 'line': text.count('\n', 0, m.start()) + 1, 'title': title,
                    'label': frame_label(text, m.end())})
    return out


def frame_sources(sources, order):
    """One {'file', 'line', 'title', 'label'} per `\\begin{frame}` outside comments, 1-based lines within each file.

    Frames are listed in typeset order: from `order[0]`, following `\\input`/`\\include` where they appear (each file
    once). Files in `order` the walk never reaches follow, in order; a reference to a file not in `sources` is skipped."""
    out, seen = [], set()

    def walk(name):
        if name in seen or name not in sources:
            return
        seen.add(name)
        text = '\n'.join(_uncomment(l) for l in sources[name].split('\n'))
        frames = iter(_file_frames(name, text))
        for m in FRAME_OR_INPUT.finditer(text):
            if m.group(1) is None:
                out.append(next(frames))
            else:
                target = m.group(1).strip()
                walk(target if PurePosixPath(target).suffix else target + '.tex')

    for name in order:
        walk(name)
    return out


def _unwrap(log):
    lines, out, i = log.split('\n'), [], 0
    while i < len(lines):
        cur = lines[i]
        while len(cur) == WRAP and i + 1 < len(lines):
            i += 1
            cur += lines[i]
        out.append(cur)
        i += 1
    return '\n'.join(out)


def overflow_pages(log):
    """Pages shipped right after an `Overfull \\vbox` or a foliodeck off-slide warning, from the `[n` page markers.

    Only the next page in sequence counts as a marker, so an echoed `[0.3]` or `[12]` is ignored. The sequence starts
    at 1, or at the first marker when the log holds no `[1` (a fragment)."""
    events = list(LOG_EVENT.finditer(_unwrap(log)))
    numbers = [int(m.group(2)) for m in events if not m.group(1)]
    expected = 1 if 1 in numbers or not numbers else numbers[0]
    pages, pending = set(), False
    for m in events:
        if m.group(1):
            pending = True
        elif int(m.group(2)) == expected:
            expected += 1
            if pending:
                pages.add(expected - 1)
                pending = False
    return pages


def _tiles(pages, page_count):
    nxt = 1
    for first, last in pages:
        if first != nxt or last < first:
            return False
        nxt = last + 1
    return nxt == page_count + 1


def frame_table(nav, log, sources, order, page_count):
    """{'frames': [{first, last, file, line, title, label}], 'overflow': [frame index], 'mapped': bool}.

    Falls back to one frame per page (mapped False) when the .nav and the sources disagree about the frames."""
    pages, found = frame_pages(nav), frame_sources(sources, order)
    mapped = bool(pages) and len(pages) == len(found) and _tiles(pages, page_count)
    if mapped:
        frames = [{'first': a, 'last': b, **s} for (a, b), s in zip(pages, found)]
    else:
        frames = [{'first': p, 'last': p, 'file': None, 'line': None, 'title': '', 'label': ''} for p in range(1, page_count + 1)]
    overflow = sorted({i for p in overflow_pages(log) for i, f in enumerate(frames) if f['first'] <= p <= f['last']})
    return {'frames': frames, 'overflow': overflow, 'mapped': mapped}
