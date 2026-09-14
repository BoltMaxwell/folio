'use client';
import { paperFetch, projectUrl, currentProject } from '@/lib/paper-project';

import {useEffect, useState} from 'react';
import {ArrowUp, Check, ExternalLink, FileImage, Library, LoaderCircle, Sparkles, Upload, X} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {DocumentChat} from '@/components/document-chat';

type Job = {id:string;mode:string;path:string;document:string;selection:string;instruction:string;status:string;created:number;response?:string;replacement?:string;error?:string};
type Figure = {path:string;bytes:number};
type Selection = {from:number;to:number;text:string};
const prompts: Record<string,string> = {
 review:'Review for scientific correctness, clarity, unsupported claims and journal suitability. Prioritize actionable issues.',
 edit:'Improve clarity and flow while preserving every scientific claim, citation and LaTeX command. Return the full replacement passage.',
 rate:'Score clarity, correctness, evidence, structure and journal fit out of 10. Justify each score and suggest improvements.',
 literature:'Check the claims against primary literature. Read relevant sources and link support, contradictions and missing citations. Never invent references.',
 figure:'Inspect the selected figure for units, scientific clarity, legibility and journal formatting. Propose a caption and concrete improvements.',
};
async function api<T>(path:string, body?:unknown):Promise<T>{
 const r=await paperFetch('/latex-api/'+path, body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-Folio-Write':'1'},body:JSON.stringify(body)});
 const value:unknown=await r.json();if(!r.ok)throw Error(value&&typeof value==='object'&&'error' in value?String(value.error):'Request failed');return value as T;
}
function linkedText(text:string){return text.split(/(https?:\/\/[^\s<>]+)/g).map((part,i)=>/^https?:/.test(part)?<a key={i} href={part.replace(/[).,]+$/,'')} target="_blank" rel="noopener noreferrer">{part}</a>:part);}
function tex(text:string){return text.replace(/[\\{}%&#_$]/g,c=>({'\\':'\\textbackslash{}','{':'\\{','}':'\\}','%':'\\%','&':'\\&','#':'\\#','_':'\\_','$':'\\$'}[c]||c));}

export function AssistantPane({open,onClose,path,document,selection,onSave,onReplace,onInsert,onOpen}: {
 open:boolean;onClose:()=>void;path:string;document:string;selection:Selection;onSave:()=>Promise<boolean>;
 onReplace:(job:Job)=>void;onInsert:(text:string)=>void;onOpen:(path:string)=>Promise<boolean>;
}){
 const [effort,setEffort]=useState('high');
 useEffect(()=>{try{const saved=localStorage.getItem('folio-effort:'+currentProject());if(saved&&['low','medium','high','xhigh','ultra'].includes(saved))setEffort(saved);}catch{}},[]);
 function chooseEffort(value:string){setEffort(value);try{localStorage.setItem('folio-effort:'+currentProject(),value);}catch{}}
 const [tab,setTab]=useState('chat'),[mode,setMode]=useState('review'),[instruction,setInstruction]=useState('');
 const [account,setAccount]=useState('Checking your login'),[connected,setConnected]=useState(false);
 const [jobs,setJobs]=useState<Job[]>([]),[selected,setSelected]=useState<string|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [busy,setBusy]=useState(false),[proposal,setProposal]=useState(false),[packet,setPacket]=useState('');
 const [figures,setFigures]=useState<Figure[]>([]),[figure,setFigure]=useState(''),[caption,setCaption]=useState(''),[width,setWidth]=useState(84),[dpi,setDpi]=useState(300);
 const [doi,setDoi]=useState(''),[bib,setBib]=useState('');
 const job=jobs.find(j=>j.id===selected);
 async function refresh(){setJobs(await api<Job[]>('assistant/jobs'));}
 useEffect(()=>{if(!open)return;void api<{connected:boolean;message:string}>('assistant/account').then(a=>{setAccount(a.message);setConnected(a.connected);}).catch(e=>setError(e.message));void refresh().catch(e=>setError(e.message));void api<Figure[]>('figures').then(setFigures).catch(e=>setError(e.message));const timer=setInterval(()=>void refresh().catch(()=>{}),4000);return()=>clearInterval(timer);},[open]);
 async function perform(fn:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await fn();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function submit(){await perform(async()=>{if(!await onSave())throw Error('Resolve unsaved changes before submitting.');const result=await api<Job>('assistant/start',{mode,effort,path,document,selection:selection.text||document,instruction:instruction.trim()||prompts[mode],figure});setSelected(result.id);setProposal(false);await refresh();});}
 function handoff(){setPacket(`Please help with this Experiments in Fluids manuscript. Preserve scientific meaning and never invent results or references.\n\n${instruction.trim()||prompts[mode]}\n\nFile: ${path}\nSelected passage:\n${selection.text||document}\n\nFull file:\n${document}`);}
 async function upload(file:File){await perform(async()=>{if(file.size>15_000_000)throw Error('Choose a figure smaller than 15 MB.');const data=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=reject;reader.readAsDataURL(file);});const result=await api<{path:string}>('figures/upload',{name:file.name,data});setFigures(await api<Figure[]>('figures'));setFigure(result.path);setNotice('Figure imported.');});}
 if(!open)return null;
 return <aside className="research-pane" aria-label="Manuscript assistant">
 <div className="research-heading"><div><Sparkles/><strong>Paper workspace</strong></div><Button size="icon" variant="ghost" onClick={onClose} aria-label="Close assistant"><X/></Button></div>
 <nav className="research-tabs"><button aria-pressed={tab==='chat'} onClick={()=>setTab('chat')}>Chat</button><button aria-pressed={tab==='assistant'} onClick={()=>setTab('assistant')}><Sparkles/>Review</button><button aria-pressed={tab==='figures'} onClick={()=>setTab('figures')}><FileImage/>Figures</button><button aria-pressed={tab==='references'} onClick={()=>setTab('references')}><Library/>References</button></nav>
 <label className="codex-effort">Codex effort<select aria-label="Codex reasoning effort" value={effort} onChange={e=>chooseEffort(e.target.value)}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="xhigh">Extra high</option><option value="ultra">Ultra</option></select></label>
 <div className="research-content">
 {error&&<div role="alert" className="research-error">{error}</div>}{notice&&<p role="status" className="research-notice">{notice}</p>}
 {tab==='chat'&&<DocumentChat effort={effort} jobs={jobs} connected={connected} path={path} document={document} selection={selection.text} onSave={onSave} onReplace={onReplace} refresh={refresh}/>}
 {tab==='assistant'&&<><p className="account-status">{connected?<Check/>:<LockIcon/>}{account}</p><label>Task<select value={mode} onChange={e=>setMode(e.target.value)}><option value="review">Review section</option><option value="edit">Edit & polish</option><option value="rate">Rate section</option><option value="literature">Check literature</option><option value="figure">Review figure</option></select></label><p className="research-context">{selection.text?`${selection.text.trim().split(/\s+/).length} selected words`:'Entire current file'} · {path}</p>
 <textarea aria-label="Review instruction" value={instruction} onChange={e=>setInstruction(e.target.value)} placeholder={prompts[mode]} rows={4}/>
 {mode==='figure'&&<label>Figure<select value={figure} onChange={e=>setFigure(e.target.value)}><option value="">Select a figure</option>{figures.map(f=><option key={f.path}>{f.path}</option>)}</select></label>}
 <div className="research-actions"><Button onClick={()=>void submit()} disabled={busy||!connected||jobs.some(j=>j.status==='running')}>{busy?<LoaderCircle className="spinning"/>:<ArrowUp/>}Ask Codex</Button><Button variant="outline" onClick={handoff} title="Prepare a request for your ChatGPT tab" aria-label="ChatGPT handoff"><ExternalLink/></Button></div>
 {packet&&<div className="research-packet"><strong>ChatGPT handoff</strong><p>Open ChatGPT with your existing account. Folio cannot verify the account in that separate tab.</p><textarea aria-label="ChatGPT request" readOnly value={packet} rows={5}/><div className="research-actions"><Button variant="outline" onClick={()=>void perform(async()=>{await navigator.clipboard.writeText(packet);setNotice('Request copied.');})}>Copy request</Button><a href="https://chatgpt.com/" target="_blank" rel="noopener noreferrer">Open ChatGPT</a><button aria-label="Close handoff" onClick={()=>setPacket('')}><X/></button></div></div>}
 <h3>Requests</h3>{!jobs.length&&<p className="research-context">No reviews yet.</p>}{jobs.map(j=><button className={`research-job ${selected===j.id?'chosen':''}`} key={j.id} onClick={()=>{setSelected(j.id);setProposal(false);}}><span>{j.mode} · {j.status}</span><small>{new Date(j.created*1000).toLocaleString()}</small></button>)}
 {job?.status==='running'&&<div className="research-response"><p><LoaderCircle className="spinning"/> Reviewing…</p><Button variant="outline" onClick={()=>void perform(async()=>{await api('assistant/cancel',{id:job.id});await refresh();})}>Cancel request</Button></div>}
 {job?.error&&<p className="research-error">{job.error}</p>}{job?.response&&<div className="research-response">{linkedText(job.response)}</div>}
 {job?.replacement&&<div className="research-proposal"><Button variant="outline" onClick={()=>setProposal(!proposal)}>Compare proposed edit</Button>{proposal&&<><h4>Original</h4><pre className="before">{job.selection}</pre><h4>Proposed</h4><pre className="after">{job.replacement}</pre><Button onClick={()=>{try{onReplace(job);setNotice('Proposed edit applied; autosave will retain it.');setProposal(false);}catch(e){setError((e as Error).message);}}}>Apply proposed edit</Button></>}</div>}
 </>}
 {tab==='figures'&&<><label className="figure-import"><Upload/>Import figure<input type="file" aria-label="Import figure" accept=".png,.jpg,.jpeg,.pdf,.eps" disabled={busy} onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f);e.target.value='';}}/></label><select aria-label="Choose figure" value={figure} onChange={e=>setFigure(e.target.value)}><option value="">Select a figure</option>{figures.map(f=><option key={f.path} value={f.path}>{f.path}</option>)}</select>
 {figure&&<><div className="research-figure">{/\.(png|jpe?g)$/i.test(figure)?<img src={projectUrl('/latex-api/figure?path='+encodeURIComponent(figure))} alt={figure}/>:figure.endsWith('.pdf')?<iframe title="Figure preview" src={projectUrl('/latex-api/figure?path='+encodeURIComponent(figure))}/>:<p>EPS vector source</p>}</div><label>Width (mm)<input type="number" min={10} max={300} value={width} onChange={e=>setWidth(Number(e.target.value))}/></label><label>Caption<textarea aria-label="Figure caption" value={caption} onChange={e=>setCaption(e.target.value)} rows={3}/></label><div className="research-actions"><Button disabled={!path.endsWith('.tex')} onClick={()=>{if(width<10||width>300){setError('Choose a width between 10 and 300 mm.');return;}const label=figure.split('/').pop()!.replace(/\.[^.]+$/,'').replace(/[^a-z0-9-]/gi,'-');onInsert(`\n\\begin{figure}[htbp]\n\\centering\n\\includegraphics[width=${width}mm]{${figure}}\n\\caption{${tex(caption)}}\n\\label{fig:${label}}\n\\end{figure}\n`);setNotice('Figure inserted in source.');}}>Insert figure</Button><Button variant="outline" onClick={()=>{setMode('figure');setTab('assistant');}}>Review</Button></div><label>Export resolution<select value={dpi} onChange={e=>setDpi(Number(e.target.value))}><option value={300}>300 DPI</option><option value={600}>600 DPI</option><option value={1200}>1200 DPI</option></select></label><Button variant="outline" disabled={busy||!/\.(png|jpe?g)$/i.test(figure)} onClick={()=>void perform(async()=>{const r=await api<{path:string}>('figures/format',{path:figure,width,dpi});setFigures(await api<Figure[]>('figures'));setFigure(r.path);setNotice('Formatted copy saved. Original preserved.');})}>Save formatted copy</Button><p className="research-context">Resampling changes output size, not scientific detail.</p></>}
 </>}
 {tab==='references'&&<><label>Reference DOI<input aria-label="Reference DOI" value={doi} onChange={e=>setDoi(e.target.value)} placeholder="10.1007/..."/></label><Button disabled={busy} onClick={()=>void perform(async()=>{const r=await api<{bibtex:string}>('references/doi',{doi});setBib(r.bibtex);})}>Look up reference</Button>{bib&&<><p className="research-context">Review the imported metadata before adding it.</p><textarea aria-label="BibTeX entry" value={bib} onChange={e=>setBib(e.target.value)} rows={10}/><Button disabled={busy} onClick={()=>void perform(async()=>{if(!await onSave())throw Error('Resolve the current save first.');const current=await api<{content:string;version:string}>('file?path=references.bib');const key=/@\w+\s*\{\s*([^,]+),/.exec(bib)?.[1];if(!key)throw Error('Invalid BibTeX entry.');if(current.content.includes('{'+key+','))throw Error('Citation key already exists.');await api('file',{path:'references.bib',version:current.version,content:current.content+'\n'+bib+'\n'});setNotice('Reference added: '+key);if(path==='references.bib')await onOpen('references.bib');})}>Add to bibliography</Button></>}<div className="research-actions"><Button variant="outline" onClick={()=>void onOpen('references.bib')}>Edit bibliography</Button></div><p className="research-context">Use author–year citations with <code>\citep&#123;key&#125;</code> or <code>\citet&#123;key&#125;</code>. Enable the bibliography command in main.tex when adding citations.</p></>}
 </div></aside>;
}
function LockIcon(){return <span aria-hidden="true">○</span>;}
