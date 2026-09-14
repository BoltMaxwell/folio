'use client';
import { paperFetch, projectUrl, currentProject } from '@/lib/paper-project';

import {useEffect, useState} from 'react';
import {ExternalLink} from 'lucide-react';
import type {ChatJob} from './document-chat';
import '@/app/connector.css';

type Proposal = ChatJob & {decision:string};
type Status = {enabled:boolean;autoApply?:boolean;projectId?:string;lastCall:{tool:string;time:number}|null;proposals:Proposal[]};
async function api<T>(route:string, body?:unknown):Promise<T>{
 const r=await paperFetch('/latex-api/connector/'+route,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-Folio-Write':'1'},body:JSON.stringify(body)});
 const data:unknown=await r.json();if(!r.ok)throw Error(data&&typeof data==='object'&&'error' in data?String(data.error):'Connector unavailable');return data as T;
}

export function ChatGPTConnector({onReplace,onSave}:{onReplace:(job:ChatJob)=>void;onSave:()=>Promise<boolean>}){
 const [status,setStatus]=useState<Status|null>(null),[error,setError]=useState(''),[applied,setApplied]=useState<string[]>([]);
 async function refresh(){setStatus(await api<Status>('status'));}
 useEffect(()=>{void refresh().catch(e=>setError(e.message));const timer=setInterval(()=>void refresh().catch(()=>{}),4000);return()=>clearInterval(timer);},[]);
 async function toggle(enabled:boolean){try{setStatus(await api<Status>('configure',{enabled}));setError('');}catch(e){setError((e as Error).message);}}
 async function accept(j:Proposal){try{onReplace(j);if(!await onSave())throw Error('Edit is in the editor but could not be saved. Resolve the save before continuing.');await api('accept',{id:j.id});setApplied(a=>[...a,j.id]);setError('');await refresh();}catch(e){setError((e as Error).message);}}
 return <div className="connector-panel">
  <label className="connector-toggle"><input type="checkbox" checked={status?.enabled||false} disabled={!status} onChange={e=>void toggle(e.target.checked)}/>Allow ChatGPT manuscript access</label>
  <p className="research-context" role="status">{!status?'Checking connector…':!status.enabled?'Access paused':status.lastCall?`Last tool request: ${new Date(status.lastCall.time*1000).toLocaleString()} (${status.lastCall.tool})`:'Ready locally · awaiting first ChatGPT tool request'}</p>
  <a className="connector-open" href="https://chatgpt.com/" target="_blank" rel="noopener noreferrer">Open ChatGPT <ExternalLink size={14}/></a>
  <p className="research-context">Paper ID: {status?.projectId || currentProject()} · {status?.autoApply?'Automatic edits with local Git history':'Edits require approval'}</p>
  {status?.autoApply&&<details><summary>Saved ChatGPT edits</summary>{status.proposals.filter(j=>j.decision==='applied').map(j=><p key={j.id}>{j.path}: {j.response}</p>)}</details>}
  <details className="connector-setup"><summary>Connect this paper</summary><ol><li>Run <code>Connect ChatGPT.command</code> in the Folio folder. It asks for your tunnel ID and runtime key locally, without saving the key.</li><li>Create the tunnel in <a href="https://platform.openai.com/settings/organization/tunnels" target="_blank" rel="noopener noreferrer">OpenAI tunnel settings</a>, associated with your ChatGPT workspace.</li><li>Enable Developer mode in ChatGPT Settings → Security and login. In <a href="https://chatgpt.com/plugins" target="_blank" rel="noopener noreferrer">Plugins</a>, add Folio with Connection: Tunnel and your tunnel ID.</li><li>Add Folio to your ChatGPT conversation and ask it to read your current manuscript and selection.</li></ol><p>Conversation stays in ChatGPT. Specify the paper ID when requesting work. Saved edits are recoverable in Version history. This does not embed or mirror the ChatGPT conversation.</p></details>
  {error&&<p role="alert" className="research-error">{error}</p>}
  <h3>Proposed edits</h3>{status?.proposals.filter(j=>j.decision==='pending'&&!applied.includes(j.id)).map(j=><details className="research-proposal" key={j.id}><summary>{j.path} · {new Date(j.created*1000).toLocaleString()}</summary><p>{j.response}</p><h4>Original</h4><pre className="before">{j.selection}</pre><h4>Proposed</h4><pre className="after">{j.replacement}</pre><div className="research-actions"><button onClick={()=>void accept(j)}>Apply and save</button><button onClick={()=>void api('dismiss',{id:j.id}).then(refresh).catch(e=>setError(e.message))}>Dismiss</button></div></details>)}
  {!status?.proposals.some(j=>j.decision==='pending'&&!applied.includes(j.id))&&<p className="research-context">No pending edits.</p>}
 </div>;
}
