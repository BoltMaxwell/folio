'use client';
import { api, currentProject } from '@/lib/paper-project';

import {useEffect, useState} from 'react';
import {ArrowUp, Check, ExternalLink, LoaderCircle, Sparkles, X} from 'lucide-react';
import '@/app/connector.css';
import {Button} from '@/components/ui/button';
import {CHOICES, LABELS, MODELS_KEY, RefinePanel, type Choice, type Round} from '@/components/refine-panel';
import {PANE_MIN} from '@/lib/refine';

type Job = {id:string;group?:string;model?:'sol'|'opus';mode:string;path:string;document:string;selection:string;instruction:string;status:string;created:number;response?:string;replacement?:string;error?:string};
type Figure = {path:string;bytes:number};
type Selection = {from:number;to:number;text:string};
const prompts: Record<string,string> = {
 flow:'Review how this text flows, paragraph by paragraph. For each paragraph, say whether it follows from the one before, whether its opening sentence sets up what it does, and whether it hands off to the next. Flag missing transitions and sentences or paragraphs that are out of order. Identify each paragraph by its opening words. Comment only; do not rewrite the text.',
 edit:'Rewrite this passage so its paragraphs read as one connected argument: improve the transitions, the paragraph openings and the order of sentences. Preserve every scientific claim, citation and LaTeX command. Return the full replacement passage.',
 figure:'Inspect the selected figure for units, scientific clarity, legibility and journal formatting. Propose a caption and concrete improvements.',
};
function linkedText(text:string){return text.split(/(https?:\/\/[^\s<>]+)/g).map((part,i)=>/^https?:/.test(part)?<a key={i} href={part.replace(/[).,]+$/,'')} target="_blank" rel="noopener noreferrer">{part}</a>:part);}

export function AssistantPane({paneWidth,paneMax,onResizeStart,onResizeKey,open,onClose,path,document,selection,onSave,onReplace,onApplyRefine}: {
 paneWidth?:number;paneMax?:number;onResizeStart:(event:React.PointerEvent<HTMLDivElement>)=>void;onResizeKey:(delta:number)=>void;
 open:boolean;onClose:()=>void;path:string;document:string;selection:Selection;onSave:()=>Promise<boolean>;
 onReplace:(job:Job)=>void;onApplyRefine:(round:Round,model:string)=>void;
}){
 const [effort,setEffort]=useState('high');
 useEffect(()=>{try{const saved=localStorage.getItem('folio-effort:'+currentProject());if(saved&&['low','medium','high','xhigh','ultra'].includes(saved))setEffort(saved);}catch{}},[]);
 const [choice,setChoice]=useState<Choice>('both');
 useEffect(()=>{try{const saved=localStorage.getItem(MODELS_KEY());if(saved==='sol'||saved==='opus'||saved==='both')setChoice(saved);}catch{}},[]);
 function chooseModels(value:Choice){setChoice(value);try{localStorage.setItem(MODELS_KEY(),value);}catch{}}
 function chooseEffort(value:string){setEffort(value);try{localStorage.setItem('folio-effort:'+currentProject(),value);}catch{}}
 const [mode,setMode]=useState('refine'),[instruction,setInstruction]=useState('');
 const [account,setAccount]=useState('Checking your login'),[connected,setConnected]=useState(false);
 const [jobs,setJobs]=useState<Job[]>([]),[selected,setSelected]=useState<string|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [busy,setBusy]=useState(false),[proposal,setProposal]=useState(''),[packet,setPacket]=useState('');
 const [figures,setFigures]=useState<Figure[]>([]),[figure,setFigure]=useState(''),[chatgptAccess,setChatgptAccess]=useState<boolean|null>(null);
 const visible=jobs.filter(j=>j.mode!=='chat');
 const groupOf=(j:Job)=>j.group||j.id;
 const groups=[...new Set(visible.map(groupOf))].map(id=>visible.filter(j=>groupOf(j)===id).sort((a,b)=>(a.model||'').localeCompare(b.model||'')).reverse());
 const chosen=groups.find(g=>groupOf(g[0])===selected)||[];
 async function refresh(){setJobs(await api<Job[]>('assistant/jobs'));}
 useEffect(()=>{if(!open)return;void api<{connected:boolean;message:string}>('assistant/account').then(a=>{setAccount(a.message);setConnected(a.connected);}).catch(e=>setError(e.message));void refresh().catch(e=>setError(e.message));void api<Figure[]>('figures').then(setFigures).catch(e=>setError(e.message));void api<{enabled:boolean}>('connector/status').then(c=>setChatgptAccess(c.enabled)).catch(e=>setError(e.message));const timer=setInterval(()=>void refresh().catch(()=>{}),4000);return()=>clearInterval(timer);},[open]);
 async function perform(fn:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await fn();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function submit(){await perform(async()=>{if(!await onSave())throw Error('Resolve unsaved changes before submitting.');const result=await api<Job>('assistant/start',{mode,effort,path,document,selection:selection.text||document,instruction:instruction.trim()||prompts[mode],figure,models:choice==='both'?['sol','opus']:[choice]});setSelected(groupOf(result));setProposal('');await refresh();});}
 function handoff(){setPacket(`Please help with this Experiments in Fluids manuscript. Preserve scientific meaning and never invent results or references.\n\n${instruction.trim()||prompts[mode]}\n\nFile: ${path}\nSelected passage:\n${selection.text||document}\n\nFull file:\n${document}`);}
 if(!open)return null;
 return <aside className="research-pane" aria-label="Manuscript assistant" style={{width:paneWidth}}>
 <div className="research-resize" role="separator" aria-orientation="vertical" aria-label="Resize assistant pane" aria-valuenow={paneWidth} aria-valuemin={PANE_MIN} aria-valuemax={paneMax} tabIndex={0} onPointerDown={onResizeStart} onKeyDown={e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();onResizeKey(e.key==='ArrowLeft'?16:-16);}}}/>
 <div className="research-heading"><div><Sparkles/><strong>Review</strong></div><Button size="icon" variant="ghost" onClick={onClose} aria-label="Close assistant"><X/></Button></div>
 <label className="codex-effort">Effort<select aria-label="Reasoning effort" value={effort} onChange={e=>chooseEffort(e.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="xhigh">Extra high</option><option value="ultra">Ultra</option></select></label>
 <div className="research-content">
 {error&&<div role="alert" className="research-error">{error}</div>}{notice&&<p role="status" className="research-notice">{notice}</p>}
 <p className="account-status">{connected?<Check/>:<LockIcon/>}{account}</p><label>Task<select value={mode} onChange={e=>setMode(e.target.value)}><option value="refine">Refine sentence</option><option value="flow">Paragraph flow</option><option value="edit">Edit & polish</option><option value="figure">Review figure</option></select></label><div className="refine-models" role="group" aria-label="Models">{CHOICES.map(([value,label])=><Button key={value} size="sm" variant="outline" aria-pressed={choice===value} onClick={()=>chooseModels(value)}>{label}</Button>)}</div>{mode==='refine'?<RefinePanel choice={choice} path={path} document={document} selection={selection} effort={effort} onSave={onSave} onApply={onApplyRefine}/>:<><p className="research-context">{selection.text?`${selection.text.trim().split(/\s+/).length} selected words`:'Entire current file'} · {path}</p>
 <textarea aria-label="Review instruction" value={instruction} onChange={e=>setInstruction(e.target.value)} placeholder={prompts[mode]} rows={4}/>
 {mode==='figure'&&<label>Figure<select value={figure} onChange={e=>setFigure(e.target.value)}><option value="">Select a figure</option>{figures.map(f=><option key={f.path}>{f.path}</option>)}</select></label>}
 <div className="research-actions"><Button onClick={()=>void submit()} disabled={busy||(choice!=='opus'&&!connected)||jobs.some(j=>j.status==='running')}>{busy?<LoaderCircle className="spinning"/>:<ArrowUp/>}Ask</Button><Button variant="outline" onClick={handoff} title="Prepare a request for your ChatGPT tab" aria-label="ChatGPT handoff"><ExternalLink/></Button></div>
 {packet&&<div className="research-packet"><strong>ChatGPT handoff</strong><p>Open ChatGPT with your existing account. Folio cannot verify the account in that separate tab.</p><textarea aria-label="ChatGPT request" readOnly value={packet} rows={5}/><div className="research-actions"><Button variant="outline" onClick={()=>void perform(async()=>{await navigator.clipboard.writeText(packet);setNotice('Request copied.');})}>Copy request</Button><a href="https://chatgpt.com/" target="_blank" rel="noopener noreferrer">Open ChatGPT</a><button aria-label="Close handoff" onClick={()=>setPacket('')}><X/></button></div></div>}
 <h3>Requests</h3>{!groups.length&&<p className="research-context">No reviews yet.</p>}{groups.map(g=><button className={`research-job ${selected===groupOf(g[0])?'chosen':''}`} key={groupOf(g[0])} onClick={()=>{setSelected(groupOf(g[0]));setProposal('');}}><span>{g[0].mode} · {g.map(j=>(j.model?LABELS[j.model]+' ':'')+j.status).join(' · ')}</span><small>{new Date(g[0].created*1000).toLocaleString()}</small></button>)}
 {chosen.map(job=><section className="review-result" key={job.id}>{job.model&&<h4>{LABELS[job.model]}</h4>}
 {job?.status==='running'&&<div className="research-response"><p><LoaderCircle className="spinning"/> Reviewing…</p><Button variant="outline" onClick={()=>void perform(async()=>{await api('assistant/cancel',{id:job.id});await refresh();})}>Cancel request</Button></div>}
 {job?.error&&<p className="research-error">{job.error}</p>}{job?.response&&<div className="research-response">{linkedText(job.response)}</div>}
 {job?.replacement&&<div className="research-proposal"><Button variant="outline" onClick={()=>setProposal(proposal===job.id?'':job.id)}>Compare proposed edit</Button>{proposal===job.id&&<><h4>Original</h4><pre className="before">{job.selection}</pre><h4>Proposed</h4><pre className="after">{job.replacement}</pre><Button onClick={()=>{try{onReplace(job);setNotice('Proposed edit applied; autosave will retain it.');setProposal('');}catch(e){setError((e as Error).message);}}}>Apply proposed edit</Button></>}</div>}
 </section>)}
 </>}
 <label className="connector-toggle"><input type="checkbox" checked={chatgptAccess===true} disabled={chatgptAccess===null} onChange={e=>void perform(async()=>{const r=await api<{enabled:boolean}>('connector/configure',{enabled:e.target.checked});setChatgptAccess(r.enabled);})}/>Allow ChatGPT manuscript access</label>
 </div></aside>;
}
function LockIcon(){return <span aria-hidden="true">○</span>;}
