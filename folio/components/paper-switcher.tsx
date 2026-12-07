'use client';
import {useEffect, useState} from 'react';
import {FolderOpen, Plus, History, X} from 'lucide-react';
import {currentProject, paperFetch} from '@/lib/paper-project';

type Paper = {id:string;name:string;kind?:'deck'};
type Revision = {commit:string;time:string;message:string};
async function json<T>(response:Response):Promise<T>{const value=await response.json();if(!response.ok)throw Error(value&&typeof value==='object'&&'error' in value?String(value.error):'Project request failed.');return value as T;}
export function PaperSwitcher({onSave,onReload,path}:{onSave:()=>Promise<boolean>;onReload:()=>Promise<boolean>;path:string}) {
 const [papers,setPapers]=useState<Paper[]>([]),[name,setName]=useState(''),[panel,setPanel]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[versions,setVersions]=useState<Revision[]>([]),[kind,setKind]=useState<'paper'|'deck'>('paper'),[templates,setTemplates]=useState<{id:string;name:string}[]>([]),[template,setTemplate]=useState('plain');
 useEffect(()=>{if(panel==='new'&&kind==='deck'&&!templates.length)fetch('/latex-api/deck-templates',{cache:'no-store'}).then(r=>r.json() as Promise<{templates?:{id:string;name:string}[]}>).then(d=>setTemplates(Array.isArray(d.templates)?d.templates:[])).catch(()=>{});},[panel,kind,templates.length]);
 useEffect(()=>{fetch('/latex-api/projects').then(r=>json<{projects:Paper[]}>(r)).then(r=>setPapers(r.projects)).catch(()=>setError('Cannot load projects.'));},[]);
 async function go(id:string){if(await onSave())location.assign('/?project='+encodeURIComponent(id));}
 async function create(){setBusy(true);try{if(!await onSave())throw Error('Save the current paper before creating another.');const r=await fetch('/latex-api/projects',{method:'POST',headers:{'Content-Type':'application/json','X-Folio-Write':'1'},body:JSON.stringify(kind==='deck'?(template==='plain'?{name,kind:'deck'}:{name,kind:'deck',template}):{name})});const data=await json<Paper>(r);location.assign('/?project='+data.id);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function history(){setError('');setPanel('history');try{if(!await onSave())throw Error('Save or resolve the current draft first.');const r=await paperFetch('/latex-api/history?path='+encodeURIComponent(path));const data=await json<Revision[]>(r);setVersions(data);}catch(e){setError((e as Error).message);}}
 async function restore(commit:string){setBusy(true);try{if(!await onSave())throw Error('Save the current draft first.');const file=await paperFetch('/latex-api/file?path='+encodeURIComponent(path)).then(r=>json<{version:string}>(r));const r=await paperFetch('/latex-api/history/restore',{method:'POST',headers:{'Content-Type':'application/json','X-Folio-Write':'1'},body:JSON.stringify({path,commit,version:file.version})});await json(r);if(!await onReload())throw Error('Restored on disk; reload the editor.');setPanel('');}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <div className="paper-switcher">
  <FolderOpen size={17}/><select aria-label="Paper project" value={currentProject()} onChange={e=>void go(e.target.value)} disabled={busy}>{papers.map(p=><option key={p.id} value={p.id}>{p.kind==='deck'?`${p.name} · deck`:p.name}</option>)}</select>
  <button title="New paper or deck" aria-label="New paper or deck" onClick={()=>{setPanel('new');setError('');}}><Plus size={18}/></button>
  <button title="Version history" aria-label="Version history" onClick={()=>void history()}><History size={18}/></button>
  {panel&&<div className="paper-modal-backdrop"><section className="paper-modal" role="dialog" aria-modal="true" aria-label={panel==='new'?'New project':'Version history'}>
   <header><h2>{panel==='new'?(kind==='deck'?'New deck':'New paper'):`Versions: ${path}`}</h2><button aria-label="Close project dialog" onClick={()=>setPanel('')}><X size={18}/></button></header>
   {panel==='new'?<form onSubmit={e=>{e.preventDefault();void create();}}><fieldset className="paper-kind"><legend>Kind</legend>{(['paper','deck'] as const).map(k=><label key={k}><input type="radio" name="paper-kind" value={k} checked={kind===k} onChange={()=>setKind(k)}/>{k==='deck'?'Deck (slides)':'Paper'}</label>)}</fieldset>{kind==='deck'&&templates.length>1&&<label>Template<select value={template} onChange={e=>setTemplate(e.target.value)}>{templates.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label>}<label>{kind==='deck'?'Deck name':'Paper name'}<input autoFocus value={name} maxLength={80} required onChange={e=>setName(e.target.value)}/></label><button disabled={busy||!name.trim()} type="submit">{kind==='deck'?'Create deck':'Create paper'}</button></form>:<><p>Local Git history. Restoring creates a new version.</p>{versions.map(v=><div className="paper-version" key={v.commit}><div><strong>{v.message}</strong><small>{new Date(v.time).toLocaleString()} · {v.commit.slice(0,8)}</small></div><button disabled={busy} onClick={()=>void restore(v.commit)}>Restore</button></div>)}</>}
   {error&&<p role="alert">{error}</p>}
  </section></div>}
 </div>;
}
