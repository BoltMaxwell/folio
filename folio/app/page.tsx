'use client';
import { paperFetch, projectUrl, currentProject } from '@/lib/paper-project';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { Braces, Check, FileCode2, FileText, Info,
  ListChecks, LoaderCircle, LockKeyhole, Maximize2, Moon, RefreshCw, Sun, UnfoldVertical } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { LatexEditor } from '@/components/latex-editor';
import { type Build, type Target } from '@/components/latex-pdf';
import { DocumentViewer, clampZoom } from '@/components/document-viewer';
import { ObjectivesPane } from '@/components/objectives-pane';
import { AssistantPane } from '@/components/assistant-pane';
import { PaperSwitcher } from '@/components/paper-switcher';
import { Sparkles } from 'lucide-react';
import { requestObjectiveSolution } from '@/lib/manual-navigation';
import { applyRefine, clampPaneWidth, PANE_MIN } from '@/lib/refine';

type SourceFile = { path: string; label: string };
type Source = { path: string; content: string; version: string; projectRevision?: string; files?: SourceFile[] };
type Status = { building: boolean; error: string; log: string; latest: Build | null; projectRevision: string; files: SourceFile[]; path: string; initialFile: string };
type Jump = { path: string; line: number; exact?: boolean; stale?: boolean };
const BACKUP = () => 'folio-portable-source:' + currentProject() + ':';
// Per-project UI preferences that survive a reload: the file last open in the editor, whether the assistant pane is
// shown, the PDF zoom, and where the manuscript was scrolled to. The position is a page and a fraction of that page's
// height rather than a pixel offset, so it still lands on the same passage at another zoom or pane width.
const PREFS = () => 'folio-prefs:' + currentProject();
type Position = { page: number; fraction: number };
type Prefs = { file?: string; assistant?: boolean; zoom?: number; position?: Position; paneWidth?: number; paneOverlayWidth?: number };
const SHEET_INSET = 16; // Pixels between the pane top and a sheet's top when a page is navigated to.
function positionOf(root: HTMLElement): Position | null {
  const line = root.getBoundingClientRect().top + SHEET_INSET;
  const papers = [...root.querySelectorAll<HTMLElement>('[data-page] .pdf-paper')];
  const paper = papers.find(p => p.getBoundingClientRect().bottom > line) || papers.at(-1);
  if (!paper || !paper.clientHeight) return null;
  const page = Number(paper.parentElement?.dataset.page);
  if (!page) return null;
  return { page, fraction: Math.max(0, Math.min(1, (line - paper.getBoundingClientRect().top) / paper.clientHeight)) };
}
function readPrefs(): Prefs { try { return JSON.parse(localStorage.getItem(PREFS()) || '{}'); } catch { return {}; } }
function writePrefs(patch: Prefs) { try { localStorage.setItem(PREFS(), JSON.stringify({ ...readPrefs(), ...patch })); } catch { /* Storage unavailable. */ } }

async function api<T>(path: string, body?: unknown): Promise<T> {
  try {
    const response = await paperFetch('/latex-api/' + path, {
      signal: AbortSignal.timeout(15000),
      ...(body === undefined ? { cache: 'no-store' as const } : {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Folio-Write': '1' }, body: JSON.stringify(body),
      }),
    });
    const value: unknown = await response.json();
    if (!response.ok) throw new Error(value && typeof value === 'object' && 'error' in value ? String(value.error) : 'The local editor is unavailable.');
    return value as T;
  } catch (err) {
    if ((err as Error).name === 'TimeoutError' || (err as Error).name === 'AbortError') {
      throw new Error('The local editor did not respond within 15 seconds. Your source buffer is retained; try again.');
    }
    throw err;
  }
}

export default function LatexStudio() {
  const [status, setStatus] = useState<Status | null>(null);
  const [source, setSource] = useState<Source>({ path: 'manuscript.tex', content: '', version: '' });
  const [loaded, setLoaded] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [saveStatus, setSaveStatus] = useState('Connecting');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('Click a paragraph or equation in the PDF to edit its source.');
  const [dark, setDark] = useState(false);
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [paneStored, setPaneStored] = useState<{ docked?: number; overlay?: number }>({});
  const [paneView, setPaneView] = useState({ overlay: false, parent: 0, viewport: 0 });
  const paneDrag = useRef<(() => void) | null>(null);
  const [split, setSplit] = useState(50);
  const [logs, setLogs] = useState(false);
  const [focus, setFocus] = useState(false);
  const [mobile, setMobile] = useState('source');
  const [cursor, setCursor] = useState({ line: 1, column: 1 });
  const [jump, setJump] = useState<{ line: number; token: number } | null>(null);
  const [pdfTarget, setPdfTarget] = useState<Target | null>(null);
  const [recovery, setRecovery] = useState<Source | null>(null);
  const [syncBusy, setSyncBusy] = useState(false);
  const [objectivesOpen, setObjectivesOpen] = useState(false);
  const [assistantOpen, setAssistantOpen] = useState(true);
  const [selection, setSelection] = useState({from:0,to:0,text:''});
  const state = useRef({ path: 'manuscript.tex', content: '', saved: '', version: '', loaded: false });
  const saving = useRef<Promise<boolean> | null>(null);
  const loading = useRef(0);
  const wasBuilding = useRef(false);
  const scroll = useRef<HTMLDivElement>(null);
  const workspace = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!loaded || switching || recovery) return;
    const publish = () => {
      if (document.visibilityState === 'visible') void api('connector/editor', {
        path: source.path, document: source.content, selection: selection.text,
      }).catch(() => {});
    };
    const timer = setTimeout(publish, 400);
    window.addEventListener('focus', publish);
    return () => { clearTimeout(timer); window.removeEventListener('focus', publish); };
  }, [loaded, switching, recovery, source.path, source.content, selection.text]);

  function retain(text: string) {
    try { localStorage.setItem(BACKUP() + state.current.path, JSON.stringify({ path: state.current.path, content: text, version: state.current.version })); }
    catch { /* Disk autosave is independent of browser recovery storage. */ }
  }
  function edit(text: string) {
    if (!state.current.loaded || recovery) return;
    state.current.content = text; setSource(previous => ({ ...previous, content: text }));
    setSaveStatus(text === state.current.saved ? 'Saved' : 'Unsaved changes'); retain(text);
  }
  async function save(): Promise<boolean> {
    if (!state.current.loaded || recovery) return false;
    if (saving.current) { if (!(await saving.current)) return false; return save(); }
    if (state.current.saved === state.current.content) return true;
    const submitted = { path: state.current.path, content: state.current.content, version: state.current.version };
    setSaveStatus('Saving');
    const request = (async () => {
      try {
        const saved = await api<Source>('file', submitted);
        state.current.version = saved.version; state.current.saved = submitted.content;
        setStatus(previous => previous ? { ...previous, projectRevision: saved.projectRevision || previous.projectRevision, files: saved.files || previous.files } : previous);
        setError('');
        if (state.current.content === submitted.content) {
          setSaveStatus('Saved');
          try { localStorage.removeItem(BACKUP() + submitted.path); } catch { /* Optional cache. */ }
        } else { setSaveStatus('Unsaved changes'); retain(state.current.content); }
        return true;
      } catch (err) { setSaveStatus('Not saved'); setError((err as Error).message); return false; }
    })();
    saving.current = request;
    try { return await request; } finally { saving.current = null; }
  }
  async function openFile(path: string, line?: number): Promise<boolean> {
    const token = ++loading.current;
    if (state.current.loaded && !(await save())) return false;
    if (token !== loading.current) return false;
    setSwitching(true);
    try {
      // SyncTeX maps to the current disk source, even for an already-open file.
      const file = await api<Source>('file?path=' + encodeURIComponent(path));
      if (token !== loading.current) return false;
      if (state.current.loaded && state.current.content !== state.current.saved) {
        setError('You edited while the source was loading. Your edits are retained; click the paragraph again after saving.');
        return false;
      }
      const previous = state.current;
      state.current = { ...file, saved: file.content, loaded: true };
      writePrefs({ file: path });
      setSource(file); setLoaded(true); setSaveStatus('Saved'); setError(''); setRecovery(null);
      setSelection({from:0,to:0,text:''});
      try {
        const legacy = currentProject() === 'coupled-piv' ? localStorage.getItem('folio-portable-source:' + path) : null;
        const local = JSON.parse(localStorage.getItem(BACKUP() + path) || legacy || 'null');
        const alreadySaved = previous.loaded && previous.path === path &&
          local?.version === previous.version && local?.content === previous.saved;
        if (local && typeof local.content === 'string' && local.content !== file.content && !alreadySaved) {
          setRecovery(local);
          setNotice('Choose whether to recover your browser text before jumping to the paragraph.');
          return false;
        }
      } catch { /* Invalid optional recovery entry is ignored. */ }
      setJump(line ? { line, token: Date.now() } : null);
      setCursor({ line: line || 1, column: 1 });
      return true;
    } catch (err) { setError((err as Error).message); return false; }
    finally { if (token === loading.current) setSwitching(false); }
  }
  // Restore the saved manuscript position once the first build has laid out its sheets (their aspect ratio is known
  // before the page images load), then keep the saved position current as the pane scrolls.
  const positionRestored = useRef(false);
  const buildId = status?.latest?.id;
  useEffect(() => {
    const root = scroll.current;
    if (!root || !buildId) return;
    if (!positionRestored.current) {
      const saved = readPrefs().position;
      const paper = saved ? root.querySelector<HTMLElement>(`[data-page="${saved.page}"] .pdf-paper`) : null;
      if (!saved || !paper) positionRestored.current = true; // Nothing saved, or the page no longer exists.
      else if (paper.clientHeight) { // Otherwise the pane is hidden; try again on the next build.
        root.scrollTop += paper.getBoundingClientRect().top - root.getBoundingClientRect().top + saved.fraction * paper.clientHeight - SHEET_INSET;
        positionRestored.current = true;
      }
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    const remember = () => {
      clearTimeout(timer);
      timer = setTimeout(() => { const position = positionOf(root); if (position) writePrefs({ position }); }, 250);
    };
    root.addEventListener('scroll', remember, { passive: true });
    return () => { root.removeEventListener('scroll', remember); clearTimeout(timer); };
  }, [buildId]);
  async function refresh() {
    try { setStatus(await api<Status>('status')); } catch (err) { setError((err as Error).message); }
  }
  useEffect(() => {
    void api<Status>('status').then(current => {
      const prefs = readPrefs();
      setStatus(current);
      if (typeof prefs.assistant === 'boolean') setAssistantOpen(prefs.assistant);
      const finite = (v: unknown) => typeof v === 'number' && Number.isFinite(v) ? v : undefined;
      setPaneStored({ docked: finite(prefs.paneWidth), overlay: finite(prefs.paneOverlayWidth) });
      if (typeof prefs.zoom === 'number' && Number.isFinite(prefs.zoom)) setZoom(clampZoom(Math.round(prefs.zoom)));
      void openFile(prefs.file && current.files.some(file => file.path === prefs.file) ? prefs.file : current.initialFile);
    }).catch(err => setError((err as Error).message));
    try { setDark(localStorage.getItem('folio-latex-theme-v3') === 'dark'); } catch { /* Default light. */ }
  }, []);
  useEffect(() => {
    const timer = setInterval(async () => {
      const before = state.current;
      if (!before.loaded || saving.current || before.content !== before.saved || recovery || switching) return;
      try {
        const file = await api<Source>('file?path=' + encodeURIComponent(before.path));
        if (state.current !== before || saving.current || before.content !== before.saved || file.version === before.version) return;
        state.current = {...file, saved:file.content, loaded:true};
        setSource(file); setSaveStatus('Saved'); setSelection({from:0,to:0,text:''});
        setNotice('Loaded a newer saved version of this paper.');
        void refresh();
      } catch { /* Keep the current editor buffer when the server is offline. */ }
    }, 2000);
    return () => clearInterval(timer);
  }, [recovery, switching]);
  useEffect(() => {
    const context = (document as Document & { modelContext?: {
      registerTool: (tool: Record<string, unknown>, options: { signal: AbortSignal }) => unknown;
    } }).modelContext;
    if (!context?.registerTool) return;
    const lifecycle = new AbortController();
    try {
      void Promise.resolve(context.registerTool({
        name: 'read_latex_editing_context', title: 'Read current LaTeX editing context',
        description: 'Read the author-selected source buffer and compiled-PDF status when asked to review this project. Does not save or compile.',
        inputSchema: { type: 'object', properties: {}, additionalProperties: false },
        annotations: { readOnlyHint: true, untrustedContentHint: true },
        async execute(input: unknown) {
          if (!input || typeof input !== 'object' || Array.isArray(input) || Object.keys(input).length) throw new Error('No arguments expected.');
          const current = await api<Status>('status');
          return { path: state.current.path, content: state.current.content,
            unsavedChanges: state.current.saved !== state.current.content,
            projectDirectory: current.path, buildId: current.latest?.id,
            compiling: current.building, buildError: current.error };
        },
      }, { signal: lifecycle.signal })).catch(() => {});
    } catch { /* Optional browser integration is not needed for normal editing. */ }
    return () => lifecycle.abort();
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);
  const autosave = useEffectEvent(() => { void save(); });
  useEffect(() => {
    if (!loaded || recovery) return;
    const timer = setTimeout(autosave, 900);
    return () => clearTimeout(timer);
  }, [source.content, loaded, recovery]);
  useEffect(() => {
    if (!status?.building) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try { const next = await api<Status>('status'); if (!stopped) setStatus(next); }
      catch (err) { if (!stopped) setError((err as Error).message); }
      if (!stopped) timer = setTimeout(poll, 1300);
    };
    timer = setTimeout(poll, 1300);
    return () => { stopped = true; clearTimeout(timer); };
  }, [status?.building]);
  useEffect(() => {
    if (wasBuilding.current && status && !status.building && !status.error && status.latest) {
      setNotice(`Compiled in ${status.latest.seconds}s. Click PDF text to edit its source.`);
    }
    wasBuilding.current = !!status?.building;
  }, [status?.building]);
  async function compile() {
    if (!(await save())) return;
    try { setStatus(await api<Status>('compile', {})); setNotice('Compiling the saved source. You can keep writing.'); }
    catch (err) { setError((err as Error).message); }
  }
  const keyboard = useEffectEvent((event: KeyboardEvent) => {
    if (event.target instanceof Element && event.target.closest('.objectives-pane')) return;
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') { event.preventDefault(); event.stopPropagation(); void save(); }
    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); event.stopPropagation(); void compile(); }
    if (event.key === 'Escape') setFocus(false);
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => keyboard(event);
    const leave = (event: BeforeUnloadEvent) => { if (state.current.content !== state.current.saved) { event.preventDefault(); event.returnValue = ''; } };
    // Capture our compile shortcut before CodeMirror's default insert-blank-line binding.
    window.addEventListener('keydown', key, true); window.addEventListener('beforeunload', leave);
    return () => { window.removeEventListener('keydown', key, true); window.removeEventListener('beforeunload', leave); };
  }, []);
  async function fromPdf(number: number, x: number, y: number) {
    if (!status?.latest) { setNotice('The compiled PDF is not connected yet. Use Reconnect, then click the paragraph again.'); return; }
    if (syncBusy) return;
    setSyncBusy(true);
    setNotice('Finding the paragraph in your LaTeX source...');
    try {
      if (!(await save())) {
        setNotice('Paragraph navigation is paused because the source could not be saved. Resolve the save or recovery message above; your text is retained.');
        return;
      }
      const match = await api<Jump>(`inverse?build=${status.latest.id}&page=${number}&x=${x}&y=${y}`);
      if (!(await openFile(match.path, match.line))) return;
      setMobile('source'); setFocus(false); setError('');
      setNotice(`${match.path} · line ${match.line}${match.stale ? ' · adjusted for edits since the last compile' : ' · SyncTeX match'}`);
    } catch (err) { setNotice((err as Error).message); setError((err as Error).message); }
    finally { setSyncBusy(false); }
  }
  async function toPdf() {
    if (!status?.latest || !(await save())) return;
    setSyncBusy(true);
    try {
      const target = await api<Target & { stale: boolean }>(`forward?build=${status.latest.id}&path=${encodeURIComponent(source.path)}&line=${cursor.line}`);
      setPdfTarget({ ...target, token: Date.now() }); setPage(target.page); setMobile('pdf'); setFocus(false);
      setNotice(target.stale ? 'Showing this passage in the last compiled PDF.' : 'Source location highlighted in the PDF.');
    } catch (err) { setNotice((err as Error).message); }
    finally { setSyncBusy(false); }
  }
  function toggleTheme() {
    setDark(!dark);
    try { localStorage.setItem('folio-latex-theme-v3', dark ? 'light' : 'dark'); } catch { /* Session preference still works. */ }
  }
  useEffect(() => {
    const measure = () => setPaneView({ overlay: window.matchMedia('(max-width:1400px)').matches, parent: workspace.current?.parentElement?.clientWidth ?? 0, viewport: window.innerWidth });
    measure(); window.addEventListener('resize', measure);
    return () => { window.removeEventListener('resize', measure); paneDrag.current?.(); };
  }, [assistantOpen, objectivesOpen]);
  const paneAvailable = paneView.overlay ? paneView.viewport : paneView.parent;
  const paneWidth = paneAvailable ? clampPaneWidth((paneView.overlay ? paneStored.overlay : paneStored.docked) ?? (paneView.overlay ? 400 : PANE_MIN), paneAvailable, paneView.overlay) : undefined;
  const paneMax = paneAvailable ? clampPaneWidth(Infinity, paneAvailable, paneView.overlay) : undefined;
  // Keyboard resize of the pane grip (ArrowLeft widens, ArrowRight narrows), like the source/PDF splitter.
  function nudgePane(delta: number) {
    if (!paneAvailable || paneWidth === undefined) return;
    const next = clampPaneWidth(paneWidth + delta, paneAvailable, paneView.overlay);
    setPaneStored(p => paneView.overlay ? { ...p, overlay: next } : { ...p, docked: next });
    writePrefs(paneView.overlay ? { paneOverlayWidth: next } : { paneWidth: next });
  }
  function startPaneResize(event: React.PointerEvent<HTMLDivElement>) {
    const grip = event.currentTarget, parent = workspace.current?.parentElement, pane = grip.parentElement;
    if (!parent || !pane || event.button > 0) return;
    event.preventDefault(); paneDrag.current?.();
    grip.setPointerCapture(event.pointerId);
    const overlay = window.matchMedia('(max-width:1400px)').matches;
    // The pane's right edge stays put while it is resized, so the width is that edge less the cursor in both modes.
    const right = pane.getBoundingClientRect().right;
    let latest: number | undefined;
    const move = (e: PointerEvent) => {
      const available = overlay ? window.innerWidth : parent.clientWidth;
      const raw = right - e.clientX;
      latest = clampPaneWidth(raw, available, overlay);
      setPaneStored(p => overlay ? { ...p, overlay: latest } : { ...p, docked: latest });
    };
    const stop = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop); window.removeEventListener('pointercancel', stop);
      try { grip.releasePointerCapture(event.pointerId); } catch { /* Already released. */ }
      paneDrag.current = null;
      if (latest !== undefined) writePrefs(overlay ? { paneOverlayWidth: latest } : { paneWidth: latest });
    };
    paneDrag.current = stop;
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', stop); window.addEventListener('pointercancel', stop);
  }
  function resize(event: React.PointerEvent<HTMLDivElement>) {
    if (!event.currentTarget.hasPointerCapture(event.pointerId) || !workspace.current) return;
    const rect = workspace.current.getBoundingClientRect();
    setSplit(Math.max(28, Math.min(68, (event.clientX - rect.left) / rect.width * 100)));
  }
  const outline = source.content.split('\n').flatMap((line, index) => {
    const match = line.match(/^\s*\\(section|subsection|subsubsection)\*?\{([^}]+)\}/);
    return match ? [{ title: match[2], line: index + 1 }] : [];
  });
  const dirty = saveStatus !== 'Saved' || status?.latest?.revision !== status?.projectRevision;
  async function openObjectiveSource(target: { path: string; line: number; needle?: string }) {
    if (!(await openFile(target.path))) return false;
    const index = target.needle ? state.current.content.split('\n').findIndex(line => line.includes(target.needle!)) : -1;
    const line = Math.min(state.current.content.split('\n').length, index >= 0 ? index + 1 : target.line);
    setJump({ line, token: Date.now() }); setCursor({ line, column: 1 }); setMobile('source');
    setNotice(`${target.path} · line ${line} · objective reference${index < 0 && target.needle ? ' (review-time line; text may have moved)' : ''}`);
    setObjectivesOpen(false);
    return true;
  }
  function openObjectiveSolution(id: string) {
    if (!requestObjectiveSolution(id)) return;
    setMobile('pdf'); setFocus(false);
    if (window.matchMedia('(max-width: 850px)').matches) setObjectivesOpen(false);
  }
  return <main className={`latex-studio ${focus ? 'focus-source' : ''}`}>
    <header className="studio-header"><div className="wordmark"><span className="logo"><Braces /></span><span>Folio <span className="product">/ LaTeX</span></span></div><PaperSwitcher onSave={save} path={source.path} onReload={()=>openFile(state.current.path)} /><div className="header-actions"><Button variant="ghost" size="icon" aria-label="Document chat" title="Document chat" onClick={()=>{setAssistantOpen(!assistantOpen);writePrefs({ assistant: !assistantOpen });setObjectivesOpen(false);}} aria-expanded={assistantOpen}><Sparkles/></Button><Button variant="ghost" size="icon" className="theme-button" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={toggleTheme}>{dark ? <Sun /> : <Moon />}</Button><Button className="compile-button" onClick={compile} disabled={!loaded || status?.building || !!recovery}><RefreshCw className={status?.building ? 'spinning' : ''} />{status?.building ? 'Compiling' : 'Recompile'}<kbd>⌘ ↵</kbd></Button><Button variant="outline" className="plan-toggle" aria-controls="objectives-pane" aria-expanded={objectivesOpen} aria-label="Publication objectives" title="Publication objectives" onClick={() => setObjectivesOpen(!objectivesOpen)}><ListChecks /><span>Publication objectives</span></Button></div></header>
    <nav className="mobile-tabs" aria-label="Workspace pane"><button onClick={() => setMobile('pdf')} aria-pressed={mobile === 'pdf'}><FileText />PDF</button><button onClick={() => setMobile('source')} aria-pressed={mobile === 'source'}><FileCode2 />Source</button></nav>
    <div className={`studio-workbench ${objectivesOpen ? 'plan-open' : ''}`}>
    <div className="latex-workspace" ref={workspace} data-mobile={mobile} style={{ '--split': `${split}%` } as React.CSSProperties}>
      <section className="source-pane pane" aria-label="LaTeX source">
        <div className="source-heading source-commandbar">
          <div className="file-selector"><FileCode2 /><select aria-label="Choose manuscript source file" title={source.path} value={source.path} disabled={switching || !!recovery} onChange={event => void openFile(event.target.value)}>{(status?.files.some(file => file.path === source.path) ? status.files : [...(status?.files || []), { path: source.path, label: source.path }]).map(file => <option key={file.path} value={file.path} title={file.path}>{file.label}</option>)}</select></div>
          <select className="section-select" value="" aria-label="Jump to section in source" title="Jump to section" disabled={!outline.length || !!recovery} onChange={event => setJump({ line: Number(event.target.value), token: Date.now() })}><option value="" disabled>Section...</option>{outline.map(section => <option key={section.line} value={section.line}>{section.title}</option>)}</select>
          <Button variant="ghost" className="find-pdf" aria-label="Find source location in PDF" title="Find source location in PDF" onClick={toPdf} disabled={!status?.latest || syncBusy || !!recovery}><UnfoldVertical /><span>Find in PDF</span></Button>
          <Button size="icon" variant="ghost" aria-label={focus ? 'Show PDF pane' : 'Focus source editor'} title={focus ? 'Show PDF pane' : 'Focus source editor'} onClick={() => setFocus(!focus)}><Maximize2 /></Button>
        </div>
      {error && <div className="notice error-notice"><p>{error}</p><button onClick={() => void save()}>Retry save</button><button onClick={() => void refresh()}>Reconnect</button></div>}
      {recovery && <div className="notice"><p>This browser has unsaved text for {source.path}.</p><button onClick={() => { const text = recovery.content; setRecovery(null); state.current.content = text; setSource(previous => ({ ...previous, content: text })); setSaveStatus('Unsaved changes'); retain(text); }}>Recover my text</button><button onClick={() => { localStorage.removeItem(BACKUP() + source.path); setRecovery(null); }}>Use saved source</button></div>}
      <output className="sr-only">{notice}</output>
      <LatexEditor path={source.path} content={source.content} disabled={!loaded || switching || !!recovery} dark={dark} jump={jump} onChange={edit} onCursor={(line, column) => setCursor({ line, column })} onSelection={setSelection} />
      <footer className="pane-footer source-footer compact-source-footer">
        <span className={`save-state ${saveStatus === 'Not saved' ? 'failed' : ''}`}>{saveStatus === 'Saved' ? <Check /> : <span className="save-dot" />}{saveStatus}</span>
        <span className="cursor-position">Ln {cursor.line}, Col {cursor.column}</span>
        <details className="navigation-notice"><summary title={notice} aria-label={`Navigation status: ${notice}`}>{syncBusy ? <LoaderCircle className="spinning" /> : <Info />}<span>{syncBusy ? 'Finding...' : 'Navigation'}</span></summary><div className="navigation-popover">{notice}</div></details>
        <button className={status?.error ? 'failed' : ''} onClick={() => setLogs(!logs)}>{status?.error ? 'Build error' : 'Build log'}</button>
      </footer>
      {(logs || status?.error) && <div className="build-log"><div><span>{status?.error ? 'Compilation failed. Last successful PDF retained.' : 'Compiler output'}</span><button onClick={() => setLogs(false)} disabled={!!status?.error}>Close</button></div><pre>{status?.log || 'No compiler output yet.'}</pre></div>}
      </section>
      <div className="splitter" role="separator" aria-label="Resize source and PDF panes" aria-orientation="vertical" aria-valuenow={Math.round(split)} aria-valuemin={28} aria-valuemax={68} tabIndex={0} onPointerDown={event => event.currentTarget.setPointerCapture(event.pointerId)} onPointerMove={resize} onKeyDown={event => { if (event.key === 'ArrowLeft') setSplit(Math.max(28, split - 2)); if (event.key === 'ArrowRight') setSplit(Math.min(68, split + 2)); }}><span /></div>
      <DocumentViewer build={status?.latest || null} building={!!status?.building} stale={dirty}
        page={page} onPage={setPage} zoom={zoom} onZoom={value => { setZoom(value); writePrefs({ zoom: value }); }} scrollRef={scroll} onSelect={fromPdf} target={pdfTarget} />
    </div><ObjectivesPane open={objectivesOpen} onClose={() => setObjectivesOpen(false)} onSource={openObjectiveSource} onSolution={openObjectiveSolution} />
    <AssistantPane paneWidth={paneWidth} paneMax={paneMax} onResizeStart={startPaneResize} onResizeKey={nudgePane} open={assistantOpen} onClose={()=>{setAssistantOpen(false);writePrefs({ assistant: false });}} path={source.path} document={source.content} selection={selection} onSave={save} onOpen={openFile}
      onReplace={job=>{if(recovery||switching)throw Error('Resolve the active save or recovery first.');if(job.path!==state.current.path)throw Error('Open '+job.path+' before applying this edit.');if(job.document!==state.current.content)throw Error('The file changed since this review. Compare and merge the proposed text manually.');const first=state.current.content.indexOf(job.selection);if(first<0||state.current.content.indexOf(job.selection,first+1)!==-1)throw Error('The selected passage is missing or repeated. Apply the edit manually.');edit(state.current.content.slice(0,first)+(job.replacement||'')+state.current.content.slice(first+job.selection.length));}}
      onApplyRefine={(round,model)=>{if(recovery||switching||!loaded)throw Error('Resolve the active save or recovery first.');edit(applyRefine(state.current.content,state.current.path,round,model));}}
      onInsert={text=>{if(recovery||switching||!loaded)throw Error('Resolve the active save or recovery first.');const from=Math.min(selection.from,state.current.content.length),to=Math.min(selection.to,state.current.content.length);edit(state.current.content.slice(0,from)+text+state.current.content.slice(to));}} />
    </div>
  </main>;
}
