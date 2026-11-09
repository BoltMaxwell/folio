'use client';
// "Line edits": a full-screen review of one source file. Sol/Opus suggest light rewrites of choppy sentences; the author
// accepts, edits or skips each, and Submit applies every accepted sentence in one save (notes/004, plan notes/005).
import 'katex/dist/katex.min.css';
import {useEffect, useMemo, useRef, useState} from 'react';
import {Check, LoaderCircle, RefreshCw, RotateCcw, Sparkles, Trash2, X} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {CHOICES, LABELS, MODELS_KEY, type Choice} from '@/components/refine-panel';
import {api, currentProject} from '@/lib/paper-project';
import {diffTokens, renderTokens, type RenderOptions, type Token} from '@/lib/refine';
import {acceptAll, clearAll, finalText, groups, tally, tallyText, type Decisions, type Item, type Session} from '@/lib/line-edits';

const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'ultra'];
const EMPTY: Decisions = {accepted: [], edits: {}, choices: {}};
type Loaded = Session | Record<string, never>;

function Tokens({tokens, changed, mark}: {tokens: Token[]; changed: boolean[]; mark: 'del' | 'ins'}) {
  const Mark = mark;
  return <>{tokens.map((t, i) => {
    const body = <span dangerouslySetInnerHTML={{__html: t.html}}/>;
    return <span key={i}>{t.space ? ' ' : ''}{changed[i] ? <Mark>{body}</Mark> : body}</span>;
  })}</>;
}

function readEffort(): string {
  try { const saved = localStorage.getItem('folio-effort:' + currentProject()); if (saved && EFFORTS.includes(saved)) return saved; } catch { /* Default. */ }
  return 'high';
}

export function LineEditsScreen({path, files, onOpenFile, onSave, onSubmitted, onCompile}: {
  path: string; files: {path: string; label: string}[]; onOpenFile: (p: string) => Promise<boolean>; onSave: () => Promise<boolean>;
  onSubmitted: (path: string) => void; onCompile: () => void;
}) {
  const [session, setSession] = useState<Session | null>(null);
  const [decisions, setDecisions] = useState<Decisions>(EMPTY);
  const [choice, setChoice] = useState<Choice>('both');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(''), [pollError, setPollError] = useState('');
  const [result, setResult] = useState<{applied: number[]; stale: number[]} | null>(null);
  const [source, setSource] = useState(false);
  const [editing, setEditing] = useState<{id: number; text: string} | null>(null);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  // A pending decision write wins over a poll, and a response for an older request (or another file) is dropped.
  const sequence = useRef(0), failures = useRef(0), pending = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef<{path: string; decisions: Decisions} | null>(null);

  function adopt(next: Loaded, ticket: number) {
    if (ticket !== sequence.current) return;
    const s = 'path' in next ? next as Session : null;
    setSession(s);
    if (!pending.current) setDecisions(s?.decisions ?? EMPTY);
  }
  async function load(p = path) { const ticket = ++sequence.current; adopt(await api<Loaded>('line-edits?path=' + encodeURIComponent(p)), ticket); }

  useEffect(() => {
    try { const saved = localStorage.getItem(MODELS_KEY()); if (saved === 'sol' || saved === 'opus' || saved === 'both') setChoice(saved); } catch { /* Default. */ }
  }, []);
  useEffect(() => {
    setSession(null); setDecisions(EMPTY); setResult(null); setEditing(null); setError(''); setConfirmDiscard(false);
    void load(path).catch(e => setError((e as Error).message));
  }, [path]);

  const running = session?.status === 'running';
  useEffect(() => {
    if (!running) return;
    failures.current = 0;
    const timer = setInterval(() => void load().then(() => { failures.current = 0; setPollError(''); }).catch(() => {
      if (++failures.current >= 3) setPollError('Folio is not responding; the suggestions will update when it is back.');
    }), 1500);
    return () => clearInterval(timer);
  }, [running, path]);

  async function flush() {
    if (pending.current) { clearTimeout(pending.current); pending.current = null; }
    const write = latest.current;
    latest.current = null;
    if (write) await api('line-edits/decide', {path: write.path, ...write.decisions});
  }
  function decide(next: Decisions) {
    setDecisions(next); setResult(null);
    latest.current = {path, decisions: next};
    if (pending.current) clearTimeout(pending.current);
    pending.current = setTimeout(() => {
      pending.current = null;
      const write = latest.current;
      latest.current = null;
      if (write) void api('line-edits/decide', {path: write.path, ...write.decisions}).catch(e => setError((e as Error).message));
    }, 400);
  }
  useEffect(() => () => { void flush().catch(() => undefined); }, [path]);

  function chooseModels(value: Choice) { setChoice(value); try { localStorage.setItem(MODELS_KEY(), value); } catch { /* This view only. */ } }

  async function start(mode: 'all' | 'undecided') {
    setBusy(true); setError(''); setResult(null);
    try {
      await flush();
      if (!await onSave()) throw Error('Resolve unsaved changes before generating.');
      const ticket = ++sequence.current;
      adopt(await api<Session>('line-edits/start', {path, models: choice === 'both' ? ['sol', 'opus'] : [choice], effort: readEffort(), mode}), ticket);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function cancel() {
    setError('');
    try { ++sequence.current; await api('line-edits/cancel', {path}); await load(); } catch (e) { setError((e as Error).message); }
  }
  async function discard() {
    if (!confirmDiscard) { setConfirmDiscard(true); setTimeout(() => setConfirmDiscard(false), 4000); return; }
    setConfirmDiscard(false); setError(''); setResult(null);
    try {
      if (pending.current) { clearTimeout(pending.current); pending.current = null; latest.current = null; }
      ++sequence.current; await api('line-edits/discard', {path}); setSession(null); setDecisions(EMPTY); setEditing(null);
    } catch (e) { setError((e as Error).message); }
  }
  async function submit() {
    setBusy(true); setError(''); setResult(null);
    try {
      await flush();
      if (!await onSave()) throw Error('Resolve unsaved changes before submitting.');
      const ticket = ++sequence.current;
      const r = await api<{session: Session; applied: number[]; stale: number[]}>('line-edits/submit', {path});
      adopt(r.session, ticket);
      setDecisions(r.session.decisions);
      setResult({applied: r.applied, stale: r.stale});
      onSubmitted(path);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  const items = session?.items ?? [];
  const opts: RenderOptions = useMemo(() => ({citeChip: true, macros: session?.macros ?? {}}), [session?.macros]);
  const counts = tally(items, decisions);
  const open = (i: Item) => !i.applied && !i.stale;
  function toggle(item: Item) {
    if (!open(item)) return;
    const on = decisions.accepted.includes(item.id);
    decide({...decisions, accepted: on ? decisions.accepted.filter(x => x !== item.id) : [...decisions.accepted, item.id]});
  }
  function choose(item: Item, index: number) { decide({...decisions, choices: {...decisions.choices, [String(item.id)]: index}}); }
  function suggestion(item: Item) { return finalText(item, {...decisions, edits: {}}); }
  function done(item: Item, text: string) {
    const edits = {...decisions.edits};
    const changed = text !== suggestion(item);
    if (changed) edits[String(item.id)] = text; else delete edits[String(item.id)];
    const accepted = changed && !decisions.accepted.includes(item.id) ? [...decisions.accepted, item.id] : decisions.accepted;
    decide({...decisions, edits, accepted});
    setEditing(null);
  }
  function reset(item: Item) {
    const edits = {...decisions.edits};
    delete edits[String(item.id)];
    decide({...decisions, edits});
    setEditing(null);
  }

  const jobs = session ? Object.entries(session.jobs) : [];
  const dropped = session?.dropped ?? {style: 0, unmatched: 0};

  return <section className="line-edits pane" aria-label="Line edits">
    <header className="line-edits-head">
      <label className="line-edits-file">File
        <select value={path} onChange={e => void onOpenFile(e.target.value)} disabled={busy}>
          {files.map(f => <option key={f.path} value={f.path}>{f.label}</option>)}
        </select>
      </label>
      <p className="line-edits-help">Click a suggestion to accept it. Edit to change it. Submit applies every accepted sentence in one save.</p>
      <div className="line-edits-tools">
        <div className="refine-models" role="group" aria-label="Models">{CHOICES.map(([value, label]) =>
          <Button key={value} size="sm" variant="outline" aria-pressed={choice === value} onClick={() => chooseModels(value)}>{label}</Button>)}</div>
        {!session?.items?.length
          ? <Button size="sm" onClick={() => void start('all')} disabled={busy || running}>{busy || running ? <LoaderCircle className="spinning"/> : <Sparkles/>}Generate</Button>
          : <>
            <Button size="sm" onClick={() => void start('undecided')} disabled={busy || running}><RefreshCw/>Regenerate undecided</Button>
            <Button size="sm" variant="outline" onClick={() => void discard()} disabled={busy || running}><Trash2/>{confirmDiscard ? 'Discard all suggestions?' : 'Start over'}</Button>
          </>}
        {running && <Button size="sm" variant="outline" onClick={() => void cancel()}><X/>Cancel</Button>}
        <Button size="sm" variant="ghost" onClick={() => decide(acceptAll(items, decisions))} disabled={!items.some(open)}>Accept all</Button>
        <Button size="sm" variant="ghost" onClick={() => decide(clearAll(decisions))} disabled={!decisions.accepted.length}>Clear all</Button>
        <Button size="sm" variant="ghost" aria-pressed={source} onClick={() => setSource(!source)}>Show LaTeX source</Button>
      </div>
    </header>
    <div className="line-edits-body">
      {!items.length && <p className="line-edits-empty">{running ? 'Reading the file…' : session?.status === 'complete' ? 'No suggestions. The prose reads well as it is.' : 'Generate suggestions for this file.'}</p>}
      {groups(items).map((group, g) => <div key={g} className="line-edits-group">
        <h3>{group.sec}</h3>
        {group.items.map(item => {
          const accepted = decisions.accepted.includes(item.id);
          const text = finalText(item, decisions);
          const edited = typeof decisions.edits[String(item.id)] === 'string';
          const before = renderTokens(item.orig, opts), after = renderTokens(text, opts);
          const [oldChanged, newChanged] = diffTokens(before, after);
          const option = item.options[decisions.choices[String(item.id)] ?? 0] ?? item.options[0];
          const state = item.applied ? ' applied' : item.stale ? ' stale' : '';
          return <article key={item.id} className={`line-edit${state}`} aria-label={`Suggestion ${item.id}`}>
            <span className="line-edit-number">{item.id}</span>
            <div className="line-edit-main">
              {source
                ? <><pre className="line-edit-source orig">{item.orig}</pre><pre className="line-edit-source final">{text}</pre></>
                : <><div className="line-edit-orig"><Tokens tokens={before} changed={oldChanged} mark="del"/></div>
                  <button type="button" className="line-edit-box" aria-pressed={accepted} disabled={!open(item)} onClick={() => toggle(item)}
                    title={item.applied ? 'Applied' : item.stale ? 'The text changed since this suggestion' : accepted ? 'Click to skip' : 'Click to accept'}>
                    <Tokens tokens={after} changed={newChanged} mark="ins"/>
                    {accepted && <span className="line-edit-accepted"><Check/>Accepted</span>}
                  </button></>}
              {editing?.id === item.id && <div className="line-edit-editor">
                <textarea aria-label={`Edit suggestion ${item.id}`} value={editing.text} rows={Math.min(8, Math.max(2, Math.ceil(editing.text.length / 90)))}
                  onChange={e => setEditing({id: item.id, text: e.target.value})}/>
                <div><Button size="sm" onClick={() => done(item, editing.text)}><Check/>Done</Button>
                  <Button size="sm" variant="ghost" onClick={() => reset(item)}><RotateCcw/>Reset to suggestion</Button></div>
              </div>}
              <div className="line-edit-meta">
                {item.options.length > 1 && <span className="refine-models line-edit-models" role="group" aria-label={`Model for suggestion ${item.id}`}>
                  {item.options.map((o, k) => <Button key={k} size="sm" variant="outline" disabled={!!item.applied}
                    aria-pressed={(decisions.choices[String(item.id)] ?? 0) === k} onClick={() => choose(item, k)}>{LABELS[o.model as 'sol' | 'opus'] ?? o.model}</Button>)}
                </span>}
                {open(item) && editing?.id !== item.id && <button type="button" className="line-edit-link" onClick={() => setEditing({id: item.id, text})}>Edit</button>}
                {edited && <span className="badge">Your edit</span>}
                {item.revised && <span className="badge">Revised</span>}
                {item.applied && <span className="badge ok">Applied</span>}
                {item.stale && <span className="badge warn">Text changed</span>}
              </div>
              {option?.warnings?.length > 0 && <ul className="refine-warning line-edit-warnings">{option.warnings.map((w, k) => <li key={k}>{w}</li>)}</ul>}
              {option?.note && <small className="line-edit-note">{option.note}</small>}
            </div>
          </article>;
        })}
      </div>)}
    </div>
    <footer className="line-edits-foot">
      <div className="line-edits-status" role="status">
        <strong>{tallyText(counts)}</strong>
        {jobs.filter(([, j]) => j.status === 'running').map(([name]) => <span key={name}><LoaderCircle className="spinning"/>{LABELS[name as 'sol' | 'opus'] ?? name} is reading…</span>)}
        {!running && dropped.style > 0 && <span>{dropped.style} suggestion{dropped.style === 1 ? '' : 's'} dropped for a colon or semicolon</span>}
        {!running && dropped.unmatched > 0 && <span>{dropped.unmatched} could not be matched to the file</span>}
        {result && <span className="line-edits-result">Applied {result.applied.length}.{result.stale.length > 0 && ` Skipped ${result.stale.length} whose text changed: ${result.stale.map(i => '#' + i).join(', ')}.`}
          {result.applied.length > 0 && <Button size="sm" variant="outline" onClick={onCompile}>Recompile</Button>}</span>}
      </div>
      {(error || pollError || session?.error) && <div role="alert" className="research-error">{error || pollError || session?.error}</div>}
      <Button onClick={() => void submit()} disabled={busy || running || counts.accepted === 0}>{busy ? <LoaderCircle className="spinning"/> : <Check/>}Submit</Button>
    </footer>
  </section>;
}
