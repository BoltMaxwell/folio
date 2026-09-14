'use client';
import { paperFetch, projectUrl, currentProject } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { ArrowLeft, ArrowUpRight, BookOpen, Check, CheckCheck, ClipboardCopy, ListChecks, LoaderCircle, Plus, Send, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { solutionForObjective } from '@/lib/manual-navigation';

type Objective = {
  id: string; title: string; summary: string; deliverable: string; priority: 'high' | 'medium' | 'final';
  suitability: 'codex' | 'author' | 'either'; owner: 'unassigned' | 'author' | 'codex';
  status: 'todo' | 'active' | 'queued' | 'blocked' | 'review' | 'done' | 'skipped'; notes: string; version: string; overrideReason?: string;
  checks: { id: string; text: string; done: boolean }[];
  activity?: { at: string; text: string }[]; updatedAt: string;
  sources: { path: string; line: number; needle?: string; label: string }[];
};
type Board = { tasks: Objective[]; revision: string; path: string; monitoring?: { enabled: boolean; intervalMinutes?: number } };
type Draft = { text: string; base: string };
type Handoff = { text: string; count: number };
const statusLabels = { todo: 'To do', active: 'In progress', queued: 'Queued for Codex', blocked: 'Needs input', review: 'Ready for review', done: 'Done', skipped: "Won't do" };
const priorities = { high: 'High impact', medium: 'Next', final: 'Final pass' };
const owners = { unassigned: 'Unassigned', author: 'Me', codex: 'Codex' };
const suitability = { codex: 'Codex can handle this using existing evidence.', author: 'Needs your verified facts. Codex can help with wording afterward.', either: 'You can write this, or queue a draft for Codex to prepare for your review.' };
const STORAGE = 'folio-objective-drafts-v1';

async function request<T>(path = '', body?: unknown): Promise<T> {
  const response = await paperFetch('/latex-api/objectives' + path, {
    cache: 'no-store', signal: AbortSignal.timeout(15000),
    ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Folio-Write': '1' }, body: JSON.stringify(body) }),
  });
  const value: unknown = await response.json();
  if (!response.ok) throw new Error(value && typeof value === 'object' && 'error' in value ? String(value.error) : 'Could not save the objective. Your draft is retained.');
  return value as T;
}

export function ObjectivesPane({ open, onClose, onSource, onSolution }: {
  open: boolean; onClose: () => void;
  onSource: (source: Objective['sources'][number]) => Promise<boolean>;
  onSolution: (objectiveId: string) => void;
}) {
  const [board, setBoard] = useState<Board | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useState('open');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [handoff, setHandoff] = useState<Handoff | null>(null);
  const [adding, setAdding] = useState(false);
  const [newTask, setNewTask] = useState({ title: '', summary: '', deliverable: '', checks: '' });
  const [overrideReasons, setOverrideReasons] = useState<Record<string, string>>({});
  const createId = useRef('');
  const mounted = useRef(true);
  const inFlight = useRef(false);
  const draftsHydrated = useRef(false);

  async function refresh() {
    try { const value = await request<Board>(); if (mounted.current) setBoard(value); }
    catch (err) { if (mounted.current) setError((err as Error).message); }
  }
  useEffect(() => {
    mounted.current = true;
    queueMicrotask(() => {
      if (!mounted.current) return;
      void refresh();
      try {
        const saved = JSON.parse(localStorage.getItem(STORAGE) || '{}');
        const valid: Record<string, Draft> = {};
        if (saved && typeof saved === 'object') for (const [id, draft] of Object.entries(saved)) {
          if (draft && typeof draft === 'object' && 'text' in draft && 'base' in draft && typeof draft.text === 'string' && typeof draft.base === 'string') valid[id] = { text: draft.text, base: draft.base };
        }
        setDrafts(valid);
      } catch { /* Browser recovery is optional; disk saves are authoritative. */ }
      draftsHydrated.current = true;
    });
    return () => { mounted.current = false; };
  }, []);
  const refreshIfIdle = useEffectEvent(() => { if (!inFlight.current) void refresh(); });
  useEffect(() => {
    if (!open) return;
    refreshIfIdle();
    const timer = setInterval(refreshIfIdle, 15000);
    return () => clearInterval(timer);
  }, [open]);
  useEffect(() => {
    if (!draftsHydrated.current) return;
    try { localStorage.setItem(STORAGE, JSON.stringify(drafts)); }
    catch { /* beforeunload still warns if optional browser storage is full. */ }
  }, [drafts]);
  const warnUnsaved = useEffectEvent((event: BeforeUnloadEvent) => {
    if (Object.entries(drafts).some(([id, draft]) => draft.text !== board?.tasks.find(task => task.id === id)?.notes) || (adding && Object.values(newTask).some(Boolean))) {
      event.preventDefault();
    }
  });
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => warnUnsaved(event);
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, []);

  async function update(task: Objective, patch: Record<string, unknown>): Promise<boolean> {
    if (inFlight.current) return false;
    inFlight.current = true; setBusy(true); setError(''); setMessage(''); setHandoff(null);
    try {
      setBoard(await request<Board>('/update', { id: task.id, version: task.version, patch }));
      setMessage('Saved to the working directory.'); return true;
    } catch (err) {
      setError((err as Error).message); await refresh(); return false;
    } finally { inFlight.current = false; setBusy(false); }
  }
  function note(task: Objective, text: string) {
    setDrafts(previous => ({ ...previous, [task.id]: { text, base: previous[task.id]?.base ?? task.notes } }));
  }
  async function saveNotes(task: Objective, queue = false, extraPatch: Record<string, unknown> = {}) {
    const draft = drafts[task.id];
    if (draft && draft.text !== task.notes && draft.base !== task.notes) {
      setError('The saved note changed. Compare it with your draft below, then confirm your merged note.'); return;
    }
    const text = draft?.text ?? task.notes;
    if (await update(task, { notes: text, ...(queue ? { owner: 'codex', status: 'queued' } : {}), ...extraPatch })) {
      setDrafts(previous => {
        const next = { ...previous };
        if (next[task.id]?.text === text) delete next[task.id];
        else if (next[task.id]) next[task.id] = { ...next[task.id], base: text };
        return next;
      });
      if (queue) setMessage(board?.monitoring?.enabled ? 'Assigned. The automatic check will pick this up; progress and deliverables will appear here.' : 'Queued, not running. Use Copy handoff and send it in our chat.');
      if (extraPatch.status === 'skipped') setMessage("Marked Won't do. Removed from the work queue, not counted as completed. You can reopen it later.");
    }
  }
  function override(task: Objective) {
    void saveNotes(task, false, { status: 'skipped', overrideReason: overrideReasons[task.id] ?? task.overrideReason ?? '' });
  }
  async function copyHandoff() {
    setError('');
    try {
      const value = await request<Handoff>('/handoff');
      if (!value.count) { setMessage('Queue an objective first.'); return; }
      setHandoff(value);
      try { await navigator.clipboard.writeText(value.text); setMessage('Handoff copied. Paste it in our chat to start the queued work.'); }
      catch { setMessage('Select and copy the handoff below, then send it in our chat.'); }
    } catch (err) { setError((err as Error).message); }
  }
  async function create(event: React.SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    inFlight.current = true; setBusy(true); setError('');
    createId.current ||= crypto.randomUUID();
    try {
      const next = await request<Board>('/create', { ...newTask, checks: newTask.checks.split('\n').map(text => text.trim()).filter(Boolean), requestId: createId.current });
      setBoard(next); setSelected('custom-' + createId.current); setAdding(false);
      createId.current = ''; setNewTask({ title: '', summary: '', deliverable: '', checks: '' });
      setMessage('Objective added.');
    } catch (err) { setError((err as Error).message); }
    finally { inFlight.current = false; setBusy(false); }
  }
  const task = board?.tasks.find(task => task.id === selected);
  const solution = task ? solutionForObjective(task.id) : null;
  function selectObjective(objective: Objective) {
    setSelected(objective.id); setHandoff(null); setMessage('');
    if (solutionForObjective(objective.id)) onSolution(objective.id);
  }
  const draft = task ? drafts[task.id] : undefined;
  const noteDirty = !!task && !!draft && draft.text !== task.notes;
  const noteConflict = noteDirty && draft?.base !== task?.notes;
  const done = board?.tasks.filter(task => task.status === 'done').length || 0;
  const skipped = board?.tasks.filter(task => task.status === 'skipped').length || 0;
  const planned = (board?.tasks.length || 0) - skipped;
  const queued = board?.tasks.filter(task => task.status === 'queued' && task.owner === 'codex').length || 0;
  const tasks = (board?.tasks || []).filter(task => filter === 'all' ||
    (filter === 'open' && !['done', 'skipped'].includes(task.status)) || (filter === 'author' && task.owner === 'author' && !['done', 'skipped'].includes(task.status)) ||
    (filter === 'codex' && task.owner === 'codex' && !['done', 'skipped'].includes(task.status)) || (filter === 'done' && task.status === 'done') || (filter === 'skipped' && task.status === 'skipped'))
    .toSorted((a, b) => ['high', 'medium', 'final'].indexOf(a.priority) - ['high', 'medium', 'final'].indexOf(b.priority));

  return <aside id="objectives-pane" className="objectives-pane pane" hidden={!open} aria-label="Publication objectives" onKeyDownCapture={event => {
    if (event.key === 'Escape') { event.stopPropagation(); onClose(); }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
      event.preventDefault(); event.stopPropagation();
      if (task && !adding) void saveNotes(task);
      else setMessage(adding ? 'Use Add to plan to save this new objective.' : 'Open an objective to write or save notes.');
    }
  }}>
    <header className="objectives-heading"><div><span className="eyebrow">PUBLICATION PLAN</span><h2>Finish the paper</h2></div><Button variant="ghost" size="icon" aria-label="Close objectives pane" onClick={onClose}><X /></Button></header>
    <div className="objectives-progress"><div><span>{done} of {planned} planned complete{skipped > 0 ? ` / ${skipped} won't do` : ''}</span><span>{queued ? `${queued} queued for Codex` : 'One objective at a time'}</span></div><progress value={done} max={planned || 1} aria-label="Completed planned publication objectives" />{board?.monitoring?.enabled && <span className="objectives-monitor"><span />Automatic check configured: every {board.monitoring.intervalMinutes} min</span>}</div>
    <div className="objectives-actions"><Button variant="outline" onClick={() => { setAdding(!adding); setHandoff(null); }} aria-expanded={adding}><Plus />Add objective</Button><Button variant="outline" onClick={copyHandoff} disabled={!queued || busy}><ClipboardCopy />Copy handoff{queued > 0 && <span className="objective-count">{queued}</span>}</Button></div>
    <div className="objectives-scroll">
      {error && <div className="objective-alert" role="alert"><p>{error}</p><button onClick={() => { setError(''); void refresh(); }}>Refresh saved objectives</button></div>}
      {message && <output className="objective-message">{message}</output>}
      {handoff && <div className="handoff-box"><strong>Send this in our chat</strong><p>Nothing starts until you send it. This is the saved queue; save any draft notes first.</p><textarea aria-label="Codex handoff" readOnly value={handoff.text} onFocus={event => event.currentTarget.select()} /><Button variant="ghost" onClick={() => setHandoff(null)}>Close handoff</Button></div>}
      {adding ? <form className="objective-detail new-objective" onSubmit={create}><h3>New objective</h3><label>What needs to be done?<input required maxLength={180} value={newTask.title} onChange={event => setNewTask({ ...newTask, title: event.target.value })} /></label><label>Context<textarea maxLength={3000} value={newTask.summary} onChange={event => setNewTask({ ...newTask, summary: event.target.value })} /></label><label>Expected deliverable<input maxLength={3000} value={newTask.deliverable} onChange={event => setNewTask({ ...newTask, deliverable: event.target.value })} /></label><label>Done when <span>(one criterion per line)</span><textarea required maxLength={10000} value={newTask.checks} onChange={event => setNewTask({ ...newTask, checks: event.target.value })} /></label><Button type="submit" disabled={busy}>{busy ? <LoaderCircle className="spinning" /> : <Plus />}Add to plan</Button></form> : task ? <div className="objective-detail">
        <button className="objective-back" onClick={() => { setSelected(null); setMessage(''); }}><ArrowLeft />All objectives</button>
        <span className={`priority-label priority-${task.priority}`}>{priorities[task.priority]}</span><h3>{task.title}</h3><p>{task.summary}</p>
        {solution ? <Button variant="outline" className="objective-read-solution" onClick={() => onSolution(task.id)}><BookOpen />Read solution <span>Section {solution.section}</span></Button>
          : <p className="objective-no-solution">This objective is not in the current solution manual.</p>}
        <div className="objective-fields"><label>Owner<select value={task.owner} disabled={busy} onChange={event => void update(task, { owner: event.target.value, ...(task.status === 'queued' && event.target.value !== 'codex' ? { status: 'todo' } : {}) })}>{Object.entries(owners).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label><label>Status<select value={task.status} disabled={busy} onChange={event => { if (event.target.value === 'queued') void saveNotes(task, true); else if (event.target.value === 'skipped') override(task); else void update(task, { status: event.target.value }); }}>{Object.entries(statusLabels).map(([key, label]) => <option key={key} value={key} disabled={key === 'done' && (noteDirty || !task.checks.every(check => check.done))}>{label}</option>)}</select></label></div>
        <label className="objective-priority-field">Priority<select value={task.priority} disabled={busy} onChange={event => void update(task, { priority: event.target.value })}>{Object.entries(priorities).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
        <div className="objective-deliverable"><span className="eyebrow">DELIVERABLE</span><p>{task.deliverable || 'Describe the expected output in your notes.'}</p></div>
        <h4>Done when</h4><div className="objective-checklist">{task.checks.map(check => <label key={check.id}><input type="checkbox" checked={check.done} disabled={busy} onChange={event => void update(task, { checks: { [check.id]: event.target.checked }, ...(task.status === 'done' && !event.target.checked ? { status: 'review' } : {}) })} /><span>{check.text}</span></label>)}</div>
        <div className="objective-completion"><Button variant="outline" disabled={busy || noteDirty || task.status === 'done' || !task.checks.every(check => check.done)} onClick={() => void update(task, { status: 'done' })}><CheckCheck />{task.status === 'done' ? 'Completed' : 'Mark objective complete'}</Button><p>{task.status === 'done' ? 'You can reopen this using Status above.' : noteDirty ? 'Save your notes before completing this objective.' : 'Check each criterion above once you have verified it.'}</p></div>
        <details className="objective-override"><summary>{task.status === 'skipped' ? "Overridden: won't do" : "Override: we won't do this"}</summary><p>This removes the objective from planned work and the Codex queue without calling it completed. Its notes and history stay available.</p><label>Reason (optional)<textarea rows={2} maxLength={2000} value={overrideReasons[task.id] ?? task.overrideReason ?? ''} onChange={event => setOverrideReasons(previous => ({ ...previous, [task.id]: event.target.value }))} placeholder="Why are we leaving this out?" /></label><Button variant="outline" disabled={busy || noteConflict} onClick={() => override(task)}><X />{task.status === 'skipped' ? 'Save override reason' : "Won't do"}</Button>{task.status === 'skipped' && <Button variant="ghost" disabled={busy} onClick={() => void update(task, { status: 'todo' })}>Reopen objective</Button>}</details>
        {!!task.sources.length && <div className="objective-sources"><h4>Open in source</h4>{task.sources.map(source => <button key={source.path + source.line} disabled={busy} onClick={async () => { if (await onSource(source)) setMessage(`Opened ${source.label}. Your objective notes are retained.`); else setError('Source navigation was paused to protect your edits. Check the save or recovery message in the source pane.'); }}>{source.label}<ArrowUpRight /></button>)}</div>}
        <label className="objective-notes">Notes & instructions<textarea rows={6} maxLength={30000} placeholder="Write your interpretation, paste verified facts, or tell Codex exactly what to do..." value={draft?.text ?? task.notes} onChange={event => note(task, event.target.value)} /></label>
        {noteConflict && <div className="objective-alert"><strong>A newer note was saved</strong><p>Your draft is above. Merge anything you need from the saved note below before saving.</p><pre>{task.notes || '(Empty saved note)'}</pre><Button variant="outline" onClick={() => setDrafts(previous => ({ ...previous, [task.id]: { text: previous[task.id].text, base: task.notes } }))}>I reviewed it; use my merged draft</Button></div>}
        <div className="objective-note-actions"><span>{noteDirty ? 'Draft not yet saved' : <><Check />Notes saved</>}</span><Button variant="outline" disabled={busy || !noteDirty || noteConflict} onClick={() => void saveNotes(task)}>{busy ? <LoaderCircle className="spinning" /> : <Check />}Save notes</Button></div>
        <div className="objective-delegate"><p>{suitability[task.suitability]}</p><Button onClick={() => void saveNotes(task, true)} disabled={busy || noteConflict || task.status === 'done' || task.status === 'skipped' || (task.status === 'active' && task.owner === 'codex')}><Send />{task.status === 'skipped' ? 'Reopen before assigning' : task.status === 'active' && task.owner === 'codex' ? 'Codex work in progress' : task.status === 'queued' ? 'Update assigned instructions' : 'Assign to Codex'}</Button><p className="delegation-note">{board?.monitoring?.enabled ? `Saves your notes and adds this to the automatic queue. Checks run every ${board.monitoring.intervalMinutes} minutes while Codex and the working directory are available. Proposed manuscript edits are returned for your review, never applied over your writing.` : 'Saves your notes and queues this objective. Copy the handoff and send it here to begin. Codex work comes back for your review.'}</p></div>
        <details className="objective-activity"><summary>Activity & saved progress</summary><ol>{(task.activity || []).toReversed().map((event, index) => <li key={event.at + index}><time dateTime={event.at}>{new Date(event.at).toLocaleString()}</time><p>{event.text}</p></li>)}</ol></details>
      </div> : <><div className="objective-filters" aria-label="Filter objectives">{[['open','To do'],['author','Mine'],['codex','Codex'],['done','Done'],['skipped',"Won't do"],['all','All']].map(([key, label]) => <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}</div>{!board ? <div className="objectives-empty"><LoaderCircle className="spinning" /><p>Loading your plan...</p></div> : tasks.length ? <ol className="objective-list">{tasks.map(task => <li key={task.id}><button className="objective-card" onClick={() => selectObjective(task)} title={solutionForObjective(task.id) ? 'Open objective details and its solution in the manual' : 'Open objective details'}><div className="objective-card-meta"><span className={`priority-label priority-${task.priority}`}>{priorities[task.priority]}</span><span>{task.checks.filter(check => check.done).length}/{task.checks.length} checks</span></div><h3>{task.title}</h3><div className="objective-card-footer"><span className={`objective-status status-${task.status}`}>{task.status === 'done' ? <CheckCheck /> : task.status === 'skipped' ? <X /> : <span />}{statusLabels[task.status]}</span><span className="objective-owner">{owners[task.owner]}</span></div>{solutionForObjective(task.id) && <span className="objective-solution-hint"><BookOpen />Opens its solution</span>}{drafts[task.id] && drafts[task.id].text !== task.notes && <span className="objective-draft-flag">Unsaved note</span>}</button></li>)}</ol> : <div className="objectives-empty"><ListChecks /><p>{filter === 'done' ? 'Completed objectives will appear here.' : 'No objectives in this view.'}</p><button onClick={() => setFilter('all')}>Show all objectives</button></div>}</>}
    </div><footer className="objectives-footer"><Check />Saved locally, separate from manuscript text.</footer>
  </aside>;
}
