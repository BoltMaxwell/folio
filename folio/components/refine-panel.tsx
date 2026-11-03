'use client';
// "Refine sentence" in the Review tab: Sol/Opus/Both rewrite the selected source sentence; the pane shows the old line
// and each model's line, rendered with KaTeX and word-diffed, with an Apply button per finished line (spec 002 §5.4).
import 'katex/dist/katex.min.css';
import {useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {LoaderCircle, Sparkles, X} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {api, currentProject} from '@/lib/paper-project';
import {applyState, diffTokens, refineTarget, renderTokens, utf16ToCodePoint, type Token} from '@/lib/refine';

type Selection = {from: number; to: number; text: string};
export type RefineResult = {status: 'running' | 'complete' | 'failed' | 'cancelled'; model: string; sentence: string; note: string; warnings: string[]; error: string};
export type Round = {id: string; created: number; path: string; sentence: string; start: number; end: number; paragraph: string;
  paragraph_start: number; instruction: string; effort: string; results: Partial<Record<'sol' | 'opus', RefineResult>>};
type Choice = 'sol' | 'opus' | 'both';

const LABELS = {sol: 'Sol 6.1', opus: 'Opus 5.5'} as const;
const CHOICES: [Choice, string][] = [['sol', 'Sol'], ['opus', 'Opus'], ['both', 'Both']];
const MODELS_KEY = () => 'folio-refine-models:' + currentProject();
const APPLIED_KEY = () => 'folio-refine-applied:' + currentProject();
type Latest = Round | Record<string, never>;

// One rendered line. It stays on one line while it fits; when the pane is narrower than the sentence it wraps
// (clamped to three lines with an ellipsis by CSS). The title keeps the full source text.
function Line({tokens, changed, mark, title, applied}: {tokens: Token[]; changed: boolean[]; mark: 'del' | 'ins'; title: string; applied?: boolean}) {
  const ref = useRef<HTMLDivElement>(null);
  const content = tokens.map(t => t.key).join('\u0000') + '\u0001' + changed.join();
  const [wrap, setWrap] = useState(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const had = el.classList.contains('refine-wrap');
      el.classList.remove('refine-wrap');
      const over = el.scrollWidth > el.clientWidth;
      if (had) el.classList.add('refine-wrap');
      setWrap(over);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [content]);
  const Mark = mark;
  return <div ref={ref} className={`refine-line${wrap ? ' refine-wrap' : ''}${applied ? ' applied' : ''}`} title={title}>
    {tokens.map((t, i) => {
      const body = <span dangerouslySetInnerHTML={{__html: t.html}}/>;
      return <span key={i}>{t.space ? ' ' : ''}{changed[i] ? <Mark>{body}</Mark> : body}</span>;
    })}
  </div>;
}

export function RefinePanel({path, document, selection, effort, onSave, onApply}: {
  path: string; document: string; selection: Selection; effort: string; onSave: () => Promise<boolean>;
  onApply: (round: Round, model: string) => void;
}) {
  const [choice, setChoice] = useState<Choice>('both');
  const [instruction, setInstruction] = useState('');
  const [round, setRound] = useState<Round | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [applied, setApplied] = useState<{id: string; model: string} | null>(null);
  const [pollError, setPollError] = useState('');
  // Every request that can replace the round takes a number; a response older than the newest one is dropped, so a slow
  // poll cannot undo a Cancel or a fresh start.
  const sequence = useRef(0), failures = useRef(0);
  function accept(r: Latest, ticket: number) { if (ticket === sequence.current) setRound('id' in r ? r as Round : null); }
  async function load() { const ticket = ++sequence.current; accept(await api<Latest>('refine/latest'), ticket); }

  useEffect(() => {
    try { const saved = localStorage.getItem(MODELS_KEY()); if (saved === 'sol' || saved === 'opus' || saved === 'both') setChoice(saved); } catch { /* Storage unavailable. */ }
    try { const mark = JSON.parse(sessionStorage.getItem(APPLIED_KEY()) || 'null'); if (mark && typeof mark.id === 'string' && typeof mark.model === 'string') setApplied(mark); } catch { /* Storage unavailable. */ }
    void load().catch(e => setError((e as Error).message));
  }, []);
  function markApplied(mark: {id: string; model: string}) { setApplied(mark); try { sessionStorage.setItem(APPLIED_KEY(), JSON.stringify(mark)); } catch { /* Mark lasts this view. */ } }
  function choose(value: Choice) { setChoice(value); try { localStorage.setItem(MODELS_KEY(), value); } catch { /* Session choice still works. */ } }

  const running = !!round && Object.values(round.results).some(r => r?.status === 'running');
  useEffect(() => {
    if (!running) return;
    failures.current = 0;
    const timer = setInterval(() => void load().then(() => { failures.current = 0; setPollError(''); }).catch(() => {
      if (++failures.current >= 3) setPollError('Folio is not responding; the results will update when it is back.');
    }), 1500);
    return () => clearInterval(timer);
  }, [running, round?.id]);

  const empty = !selection.text;
  const lo = Math.min(selection.from, selection.to);
  // "Regenerate" rewrites the round's original sentence again (from its stored code-point offsets). It applies with no
  // live selection, or when the selection is that same occurrence; a different selection starts a fresh "Refine". Once
  // a line was applied the original is gone from the file, so only a fresh Refine makes sense.
  const regenerate = !!round && round.path === path && applied?.id !== round.id &&
    (empty || (selection.text === round.sentence && utf16ToCodePoint(document, lo) === round.start));

  async function press() {
    setBusy(true); setError(''); setNotice('');
    try {
      if (!await onSave()) throw Error('Resolve unsaved changes before refining.');
      const models = choice === 'both' ? ['sol', 'opus'] : [choice];
      let target: Pick<Round, 'path' | 'sentence' | 'start' | 'end' | 'paragraph' | 'paragraph_start'>;
      if (regenerate && round) {
        target = {path: round.path, sentence: round.sentence, start: round.start, end: round.end, paragraph: round.paragraph, paragraph_start: round.paragraph_start};
      } else {
        // Leading and trailing whitespace (a trailing newline, a blank line before) is dropped from the selection.
        const t = refineTarget(document, selection.from, selection.to);
        if (!t) throw Error('Select a sentence to refine.');
        // The API counts Python code points; the editor counts UTF-16 units.
        target = {path, sentence: t.sentence, start: utf16ToCodePoint(document, t.start), end: utf16ToCodePoint(document, t.end),
          paragraph: t.paragraph, paragraph_start: utf16ToCodePoint(document, t.paragraphStart)};
      }
      const ticket = ++sequence.current;
      const next = await api<Round>('refine/start', {...target, instruction: instruction.trim(), models, effort});
      accept(next, ticket);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function cancel() {
    setError('');
    try { ++sequence.current; await api('refine/cancel', {}); await load(); }
    catch (e) { setError((e as Error).message); }
  }
  function apply(model: 'sol' | 'opus') {
    if (!round || applyState(applied, round.id, model) !== 'ready') return;
    setError(''); setNotice('');
    try { onApply(round, model); markApplied({id: round.id, model}); setNotice(`${LABELS[model]} applied; autosave will retain it.`); }
    catch (e) { setError((e as Error).message); }
  }

  const view = useMemo(() => {
    if (!round) return null;
    const old = renderTokens(round.sentence);
    const lines = (['sol', 'opus'] as const).flatMap(name => {
      const r = round.results[name];
      if (!r) return [];
      const tokens = r.status === 'complete' ? renderTokens(r.sentence) : [];
      const [oldChanged, changed] = r.status === 'complete' ? diffTokens(old, tokens) : [[], []];
      return [{name, r, tokens, changed, oldChanged}];
    });
    // The old line strikes a word when any finished model changed it.
    const oldChanged = old.map((_, i) => lines.some(l => l.oldChanged[i]));
    return {old, oldChanged, lines};
  }, [round]);

  return <div className="refine-panel">
    <div className="refine-models" role="group" aria-label="Refine models">
      {CHOICES.map(([value, label]) => <Button key={value} size="sm" variant="outline" aria-pressed={choice === value} onClick={() => choose(value)}>{label}</Button>)}
    </div>
    <p className="research-context">{empty ? (regenerate && round ? `Last refined sentence (Old, below) · ${round.path}` : 'Select a sentence in the editor') : `Selected sentence · ${path}`}</p>
    <textarea aria-label="Refine instruction" value={instruction} onChange={e => setInstruction(e.target.value)} placeholder="How should it change? (optional)" rows={2}/>
    <div className="research-actions">
      <Button onClick={() => void press()} disabled={(empty && !regenerate) || busy || running}>{busy ? <LoaderCircle className="spinning"/> : <Sparkles/>}{regenerate ? 'Regenerate' : 'Refine'}</Button>
      {running && <Button variant="outline" onClick={() => void cancel()}><X/>Cancel</Button>}
    </div>
    {error && <div role="alert" className="research-error">{error}</div>}{pollError && <div role="alert" className="research-error">{pollError}</div>}{notice && <p role="status" className="research-notice">{notice}</p>}
    {round && view && <div className="refine-results" aria-label="Refine results">
      <div className="refine-row"><span className="refine-label">Old</span><Line tokens={view.old} changed={view.oldChanged} mark="del" title={round.sentence}/></div>
      {view.lines.map(({name, r, tokens, changed}) => {
        const state = applyState(applied, round.id, name), isApplied = state === 'applied';
        return <div key={name} className="refine-result">
          <div className="refine-row">
            <span className="refine-label">{LABELS[name]}</span>
            {r.status === 'running' && <span className="refine-status"><LoaderCircle className="spinning"/> Refining…</span>}
            {r.status === 'cancelled' && <span className="refine-status">Cancelled</span>}
            {r.status === 'failed' && <p className="research-error refine-status">{r.error || 'The model failed.'}</p>}
            {r.status === 'complete' && <><Line tokens={tokens} changed={changed} mark="ins" title={r.sentence} applied={isApplied}/>
              <Button size="sm" variant={isApplied ? 'ghost' : 'outline'} className="refine-apply" disabled={state !== 'ready'} title={state === 'locked' ? 'One line per round. To use another, undo (⌘Z) and select the sentence again' : undefined} onClick={() => apply(name)} aria-label={`Apply ${LABELS[name]}`}>{isApplied ? 'Applied' : 'Apply'}</Button></>}
          </div>
          {r.status === 'complete' && r.warnings.length > 0 && <ul className="refine-warning">{r.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
          {r.status === 'complete' && r.note && <small className="refine-note">{r.note}</small>}
        </div>;
      })}
    </div>}
  </div>;
}
