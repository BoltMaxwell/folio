"""Line edits: a whole-file sentence review (notes/004, plan notes/005).

The pure helpers here find the prose a model may edit, locate the spans it returns, enforce the author's style rules and
apply accepted spans in one pass. The LineEdits store below them keeps one session per paper and file.
"""
import re

# ---------- prose blocks ----------

SKIP_ENVS = ('figure', 'table', 'tabular', 'tabularx', 'longtable', 'algorithm', 'algorithmic', 'verbatim', 'lstlisting',
             'minted', 'itemize', 'enumerate', 'description', 'comment', 'tikzpicture', 'thebibliography')
MATH_ENVS = ('equation', 'align', 'gather', 'multline', 'eqnarray', 'displaymath', 'math', 'split', 'aligned', 'cases')
HEADING = re.compile(r'^\s*\\(section|subsection|subsubsection|paragraph|chapter)\*?\s*(?:\[[^\]]*\])?\s*\{(.*)\}')
ENV = re.compile(r'\\(begin|end)\{([A-Za-z]+)\*?\}')
# A line holding nothing but one command and its arguments (\label{..}, \maketitle, \begin{abstract}) is not prose.
SOLE_COMMAND = re.compile(r'^\s*\\[A-Za-z@]+\*?(?:\s*\[[^\]]*\])*(?:\s*\{[^{}]*\})*\s*(?:%.*)?$')
CAPTION = re.compile(r'^\s*\\caption\*?\s*(?:\[[^\]]*\])?\s*\{')


def _depth(text):
    """Net brace depth of `text`, ignoring escaped braces and comments."""
    depth, i = 0, 0
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if c == '%':
            break
        depth += (c == '{') - (c == '}')
        i += 1
    return depth


def prose_blocks(text):
    """Paragraphs of prose a model may edit, as {sec, start, end, text} with text == source[start:end].

    Skips the preamble, comment lines, headings, sole-command lines, captions and the environments in SKIP_ENVS. Display
    maths stays inside its paragraph. `sec` is the latest \\subsection title, else the latest \\section title, else ''.
    """
    begin = text.find('\\begin{document}')
    end_doc = text.find('\\end{document}')
    lo = begin + len('\\begin{document}') if begin >= 0 else 0
    hi = end_doc if end_doc >= lo else len(text)
    blocks, current = [], None
    section = subsection = ''
    skip = 0          # Depth inside SKIP_ENVS.
    braces = 0        # Open braces left by a caption still being consumed.

    def close():
        nonlocal current
        if current:
            start, stop = current
            raw = text[start:stop]
            start += len(raw) - len(raw.lstrip())
            stop -= len(raw) - len(raw.rstrip())
            if stop > start:
                blocks.append({'sec': subsection or section, 'start': start, 'end': stop, 'text': text[start:stop]})
        current = None

    offset = lo
    for line in text[lo:hi].split('\n'):
        start, stop = offset, offset + len(line)
        offset = stop + 1
        prose = False
        if braces > 0:
            braces += _depth(line)
        elif skip:
            for kind, name in ENV.findall(line):
                if name in SKIP_ENVS:
                    skip += 1 if kind == 'begin' else -1
        elif CAPTION.match(line):
            braces = _depth(line)
        elif match := HEADING.match(line):
            title = match[2]
            if match[1] in ('section', 'chapter'):
                section, subsection = title, ''
            elif match[1] == 'subsection':
                subsection = title
        elif any(name in SKIP_ENVS and kind == 'begin' for kind, name in ENV.findall(line)):
            skip = sum((1 if kind == 'begin' else -1) for kind, name in ENV.findall(line) if name in SKIP_ENVS)
        elif not line.strip() or line.lstrip().startswith('%'):
            pass
        elif SOLE_COMMAND.match(line) and not any(name in MATH_ENVS for _, name in ENV.findall(line)):
            pass
        else:
            prose = True
        if prose:
            current = (current[0], stop) if current else (start, stop)
        else:
            close()
    close()
    return blocks


# ---------- spans ----------

def locate_span(text, orig):
    """(start, end) of the one place `orig` occurs in `text`, letting any whitespace run match any whitespace run.

    None when it occurs zero or several times, or only inside a longer word."""
    tokens = orig.split()
    if not tokens:
        return None
    pattern = r'\s+'.join(map(re.escape, tokens))
    if re.match(r'\w', tokens[0]):
        pattern = r'(?<!\w)' + pattern
    if re.search(r'\w$', tokens[-1]):
        pattern += r'(?!\w)'
    matches = [m.span() for m in re.finditer(pattern, text)]
    return matches[0] if len(matches) == 1 else None


def apply_spans(text, finals):
    """Apply {id: (orig, final)} to `text` in one pass and return (new_text, applied_ids, stale_ids).

    A span is applied only when it occurs exactly once (exact match) and does not overlap an earlier applied span."""
    stale, located = [], []
    for ident, (orig, final) in finals.items():
        first = text.find(orig) if orig else -1
        if first < 0 or text.find(orig, first + 1) >= 0:
            stale.append(ident)
        else:
            located.append((first, first + len(orig), ident, final))
    located.sort()
    kept, last = [], -1
    for start, stop, ident, final in located:
        if start < last:
            stale.append(ident)
        else:
            kept.append((start, stop, ident, final))
            last = stop
    for start, stop, _, final in reversed(kept):
        text = text[:start] + final + text[stop:]
    return text, sorted(k[2] for k in kept), sorted(stale)


def merge_items(per_model):
    """One list of items from each model's validated {sec, orig, start, end, ref, note, warnings}, in file order.

    Sol's items come first; an item on exactly the same span as an earlier one becomes a second option of it, and an
    item overlapping a different earlier span is dropped."""
    order = sorted(per_model, key=lambda name: (name != 'sol', name != 'opus', name))
    merged = []
    for name in order:
        for item in sorted(per_model[name], key=lambda i: i['start']):
            option = {'model': name, 'ref': item['ref'], 'note': item['note'], 'warnings': item['warnings']}
            same = next((m for m in merged if (m['start'], m['end']) == (item['start'], item['end'])), None)
            if same is not None:
                if all(o['model'] != name for o in same['options']):
                    same['options'].append(option)
            elif not any(item['start'] < m['end'] and m['start'] < item['end'] for m in merged):
                merged.append({'sec': item['sec'], 'orig': item['orig'], 'start': item['start'], 'end': item['end'],
                               'options': [option]})
    merged.sort(key=lambda m: m['start'])
    return [{'id': n, 'sec': m['sec'], 'orig': m['orig'], 'options': m['options'], 'revised': False, 'applied': False,
             'stale': False} for n, m in enumerate(merged, 1)]


# ---------- style ----------

STYLE_STRIP = (
    re.compile(r'\$\$.*?\$\$|\$[^$]*\$|\\\(.*?\\\)|\\\[.*?\\\]', re.S),
    re.compile(r'\\(?:[A-Za-z]*cite[A-Za-z]*|ref|cref|Cref|eqref|autoref|vref|pageref|labelcref|label|url|href|input|include)'
               r'\*?(?:\[[^\]]*\])*\{[^}]*\}'),
    re.compile(r'\\[;:]'),
)


def style_problems(latex):
    """['colon'], ['semicolon'], both or [] for prose punctuation the author bans; maths, keys and URLs do not count."""
    for pattern in STYLE_STRIP:
        latex = pattern.sub(' ', latex)
    return [name for name, mark in (('colon', ':'), ('semicolon', ';')) if mark in latex]


# ---------- macros ----------

MACRO = re.compile(r'\\(?:(?:new|renew|provide)command\*?\s*(?:\{\\([A-Za-z]+)\}|\\([A-Za-z]+))\s*(\[\d\])?|def\s*\\([A-Za-z]+))\s*\{')


def _group(text, i):
    """Index just past the brace group opening at text[i] == '{', or -1."""
    depth = 0
    for j in range(i, len(text)):
        c = text[j]
        if c == '\\':
            continue
        if c == '{' and (j == 0 or text[j - 1] != '\\'):
            depth += 1
        elif c == '}' and (j == 0 or text[j - 1] != '\\'):
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def paper_macros(sources):
    """Zero-argument macros defined in any source, as {name: body}; the first definition wins."""
    macros = {}
    for text in sources.values():
        for match in MACRO.finditer(text):
            name = match[1] or match[2] or match[4]
            stop = _group(text, match.end() - 1)
            if stop < 0 or match[3] or name in macros:
                continue
            macros[name] = text[match.end():stop - 1]
    return macros
