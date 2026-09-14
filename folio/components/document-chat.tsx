'use client';
import { paperFetch, projectUrl, currentProject } from '@/lib/paper-project';

import {useEffect, useRef, useState} from 'react';
import {ArrowUp, Check, Copy, Download, ExternalLink, Plus, Square} from 'lucide-react';
import '@/app/chat.css';
import {ChatGPTConnector} from './chatgpt-connector';

export type ChatJob = {id:string;mode:string;path:string;document:string;selection:string;instruction:string;status:string;created:number;response?:string;replacement?:string;error?:string;conversation?:string;session_id?:string};

async function request<T>(route:string, body:unknown):Promise<T>{
 const r=await paperFetch('/latex-api/'+route,{method:'POST',headers:{'Content-Type':'application/json','X-Folio-Write':'1'},body:JSON.stringify(body)});
 const data:unknown=await r.json();if(!r.ok)throw Error(data&&typeof data==='object'&&'error' in data?String(data.error):'Request failed');return data as T;
}

export function DocumentChat({effort,jobs,connected,path,document,selection,onSave,onReplace,refresh}:{effort:string;jobs:ChatJob[];connected:boolean;path:string;document:string;selection:string;onSave:()=>Promise<boolean>;onReplace:(job:ChatJob)=>void;refresh:()=>Promise<void>}){
 const [conversation,setConversation]=useState('manuscript'),[provider,setProvider]=useState('codex');
 const [message,setMessage]=useState(''),[error,setError]=useState(''),[sending,setSending]=useState(false);
 const [copied,setCopied]=useState(false);
 const bottom=useRef<HTMLDivElement>(null);
 useEffect(()=>{setConversation(localStorage.getItem('folio-chat:' + currentProject())||'manuscript');},[]);
 const turns=jobs.filter(j=>j.mode==='chat'&&j.conversation===conversation).sort((a,b)=>a.created-b.created);
 const conversations=Array.from(new Set([conversation,...jobs.filter(j=>j.mode==='chat').map(j=>j.conversation!)]));
 const running=jobs.some(j=>j.status==='running');
 const session=turns.filter(j=>j.session_id).at(-1)?.session_id;
 useEffect(()=>{setCopied(false);},[conversation,session]);
 useEffect(()=>{bottom.current?.scrollIntoView({block:'nearest'});},[turns.length,turns.at(-1)?.status]);
 function choose(id:string){setConversation(id);localStorage.setItem('folio-chat:' + currentProject(),id);setError('');}
 async function send(){
  if(!message.trim()||sending||running)return;
  setSending(true);setError('');
  try{
   if(!await onSave())throw Error('Resolve unsaved changes first.');
   await request('assistant/start',{mode:'chat',effort,conversation,instruction:message.trim(),path,document,selection:selection||document});
   setMessage('');await refresh();
  }catch(e){setError((e as Error).message);}finally{setSending(false);}
 }
 return <div className="document-chat">
  <div className="chat-provider"><button aria-pressed={provider==='codex'} onClick={()=>setProvider('codex')}>Codex</button><button aria-pressed={provider==='chatgpt'} onClick={()=>setProvider('chatgpt')}>ChatGPT connector</button></div>
  {provider==='chatgpt'?<ChatGPTConnector onReplace={onReplace} onSave={onSave}/>:<>
   <div className="chat-toolbar"><select aria-label="Conversation" value={conversation} onChange={e=>choose(e.target.value)}>{conversations.map(id=><option key={id} value={id}>{jobs.filter(j=>j.conversation===id).sort((a,b)=>a.created-b.created)[0]?.instruction.slice(0,48)||'New conversation'}</option>)}</select><button title="New conversation" aria-label="New conversation" onClick={()=>choose(crypto.randomUUID())}><Plus/></button>
    {!!turns.length&&<a title="Download conversation transcript" aria-label="Download conversation transcript" download={`folio-${conversation}.md`} href={projectUrl('/latex-api/assistant/transcript?conversation='+encodeURIComponent(conversation))}><Download size={16}/></a>}
    {session&&<a title="Open conversation in Codex" aria-label="Open conversation in Codex" href={`codex://threads/${session}`}><ExternalLink size={16}/></a>}
    {session&&<button title={copied?'Session ID copied':'Copy Codex session ID'} aria-label={copied?'Session ID copied':'Copy Codex session ID'} onClick={()=>void navigator.clipboard.writeText(session).then(()=>setCopied(true)).catch(()=>setError('Could not copy session ID: '+session))}>{copied?<Check/>:<Copy/>}</button>}
   </div>
   <div className="chat-transcript" role="log" aria-label="Document conversation">
    {turns.map(j=><article className="chat-turn" key={j.id}><div className="chat-user"><strong>You</strong><p>{j.instruction}</p><details><summary>{j.path} · source context</summary><pre>{j.selection}</pre></details></div><div className="chat-answer"><strong>Codex</strong><div className="research-response">{j.response||j.error||(j.status==='running'?'Thinking…':j.status)}</div>{j.replacement&&<details className="research-proposal"><summary>Review proposed edit</summary><h4>Original</h4><pre className="before">{j.selection}</pre><h4>Proposed</h4><pre className="after">{j.replacement}</pre><button onClick={()=>{try{onReplace(j);}catch(e){setError((e as Error).message);}}}>Apply proposed edit</button></details>}{j.status==='running'&&<button aria-label="Stop response" onClick={()=>void request('assistant/cancel',{id:j.id}).then(refresh).catch(e=>setError(e.message))}><Square/> Stop</button>}</div></article>)}<div ref={bottom}/>
   </div>
   <div className="chat-compose"><p className="research-context">{path} · {selection?`${selection.trim().split(/\s+/).length} selected words`:'Whole file'} · All manuscript sources attached</p>{error&&<p role="alert" className="research-error">{error}</p>}<textarea aria-label="Message Codex" placeholder="Discuss the paper or request a change…" value={message} rows={3} onChange={e=>setMessage(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send();}}}/><button className="chat-send" title="Send message" aria-label="Send message" disabled={!connected||sending||running||!message.trim()} onClick={()=>void send()}><ArrowUp/></button></div>
  </>}
 </div>;
}
