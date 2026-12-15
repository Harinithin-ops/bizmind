"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Activity, ArrowDownToLine, ArrowRight, ArrowUpRight, Bell, ChartNoAxesCombined, Check, ChevronRight, ChevronsUpDown, CircleAlert, Database, FileText, LayoutDashboard, LogIn, Menu, Plus, RotateCw, Send, Settings, Sparkles, TrendingUp, UploadCloud, Wallet, X } from "lucide-react";
import { api, Analytics, ApiError, blankFilters, ChatMessage, Dataset, Filters, format, json, Person, Version, workspaceApiAvailable, WorkspaceSnapshot } from "@/lib/api";
import { demoAnalytics, demoCategories, demoDatasets, demoNotices, downloadDemoSales } from "@/lib/demo";
import { Access, AccessMode, Brand } from "./access";
import { Empty, ForecastChart, GroupChart, Metrics, QualityCard, TrendChart } from "./charts";
import { AdminPanel, DatasetDetails, DatasetTable, NotificationsPanel, QualityPanel, RelationshipsPanel, ReportsPanel, roleText, SettingsPanel, UploadForm } from "./operations";
import { Button } from "./ui/button";
import { AnalysisFilters, DatasetScope } from "./workspace-controls";

const pages = [
  {id:"overview",label:"Overview",group:"Workspace",icon:LayoutDashboard,description:"Track performance and explore insights across your business data."},
  {id:"datasets",label:"Datasets",group:"Workspace",icon:Database,description:"Manage uploads, versions, categories and column mappings."},
  {id:"quality",label:"Data Quality",group:"Workspace",icon:Activity,description:"Review validation findings and cleaning operations."},
  {id:"analytics",label:"Analytics",group:"Intelligence",icon:ChartNoAxesCombined,description:"Explore metrics and patterns calculated from your business data."},
  {id:"predictions",label:"Predictions",group:"Intelligence",icon:TrendingUp,description:"Review projected trends, uncertainty and model evaluation."},
  {id:"expenses",label:"Expense Analysis",group:"Intelligence",icon:Wallet,description:"Review spending, cost breakdowns and unusual changes."},
  {id:"recommendations",label:"AI Recommendations",group:"Intelligence",icon:Sparkles,description:"Explore actions supported by evidence from the selected dataset."},
  {id:"analyst",label:"AI Business Analyst",group:"Intelligence",icon:Sparkles,description:"Ask questions about the selected business dataset."},
  {id:"reports",label:"Reports",group:"Management",icon:FileText,description:"Generate and download business performance reports."},
  {id:"notifications",label:"Notifications",group:"Management",icon:Bell,description:"Review activity and updates from your company workspace."},
  {id:"settings",label:"Company Settings",group:"Management",icon:Settings,description:"Manage your company profile, members and AI preferences."},
] as const;
type Page = typeof pages[number]["id"];
type Modal = "upload"|"category"|"filters"|null;
const filteredPages: Page[] = ["overview","analytics","predictions","expenses","recommendations","analyst","reports"];
const scopedPages: Page[] = [...filteredPages,"quality","datasets"];
const monetary = ["revenue","sales","expense","profit","gross_profit","average_order","salary","spend","cac","attributed"];
const emptyResult = demoAnalytics("inventory",blankFilters);

function Dialog({title,children,onClose}:{title:string;children:ReactNode;onClose:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const dialog=ref.current;dialog?.showModal();return()=>dialog?.close();},[]);
  return <dialog ref={ref} className="dialog" onCancel={e=>{e.preventDefault();onClose();}} onClick={e=>{if(e.target===ref.current)onClose();}} aria-labelledby="dialog-title">
    <div className="dialog-inner"><div className="panel-head"><h2 id="dialog-title">{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={onClose}><X size={21}/></button></div>{children}</div>
  </dialog>;
}

function Welcome({name,demo,hasData,action,onAnalyst}:{name?:string;demo:boolean;hasData:boolean;action:()=>void;onAnalyst:()=>void}) {
  return <section className="hero">
    <div className="hero-content"><div className="hero-tag"><Database size={14}/> {demo?"STUDIO NORTH SAMPLE WORKSPACE":"WORKSPACE OVERVIEW"}</div>
      <h2>{demo?"Explore Studio North’s performance":`Welcome back, ${name?.split(" ")[0] || "there"}`}</h2>
      <p>{demo?"Follow a year of sample revenue, expenses, and forecasts in Indian rupees.":hasData?"Review recent performance, compare periods, and ask questions about your datasets.":"Upload a CSV or Excel file to check its quality and build your first analysis."}</p>
      <div className="hero-actions">{(demo||hasData)&&<button className="hero-action" onClick={onAnalyst}><Sparkles size={16}/> Ask AI Analyst <ArrowRight size={15}/></button>}
        {demo?<button className="hero-secondary" onClick={downloadDemoSales}><ArrowDownToLine size={16}/> Download sample CSV</button>
          : !hasData&&<button className="hero-action" onClick={action}><Database size={16}/> Open datasets <ArrowRight size={15}/></button>}</div>
    </div>
    <div className="hero-art" aria-hidden="true">
      <div className="hero-orbit orbit-one"/><div className="hero-orbit orbit-two"/>
      <div className="hero-grid"/><div className="art-bars">{[42,65,55,94,82,126,144,174].map((n,i)=><i key={n} style={{height:n,opacity:0.29+i*.095}}/>)}</div>
      <svg className="art-trend" viewBox="0 0 340 145" fill="none" focusable="false"><path d="M4 130L54 110 94 118 138 74 182 88 222 47 260 56 317 13" stroke="#a4f4cd" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/><circle cx="317" cy="13" r="6" fill="#a4f4cd"/><circle cx="317" cy="13" r="12" stroke="#a4f4cd" opacity=".4"/><circle cx="222" cy="47" r="3" fill="#a4f4cd"/><circle cx="138" cy="74" r="3" fill="#a4f4cd"/></svg>
      <Sparkles className="hero-spark" size={25} strokeWidth={1.4}/>
    </div>
  </section>;
}

function Breakdown({result,expense=false}:{result:Analytics;expense?:boolean}) {
  const dimensions = Object.keys(result.groups).filter(key=>result.groups[key].length>0&&(!expense||result.groups[key].some(row=>row.expense!=null)));
  const [picked,setPicked]=useState("");
  const dimension=dimensions.includes(picked)?picked:(expense&&dimensions.includes("category")?"category":dimensions[0]);
  const rows=result.groups[dimension]||[];
  const available=Array.from(new Set(rows.flatMap(row=>Object.keys(row).filter(key=>key!=="label"&&row[key]!=null))));
  const [measure,setMeasure]=useState("");
  const metric=expense?"expense":available.includes(measure)?measure:available.includes("revenue")?"revenue":available.find(key=>key!=="records")||"records";
  return <section className="card section-card"><div className="panel-head"><div><h2>{expense?"Cost breakdown":"Business breakdown"}</h2><p>Compare reported measures across mapped dimensions.</p></div>
    <div className="action-row">{dimensions.length>0&&<select aria-label="Breakdown dimension" value={dimension} onChange={e=>setPicked(e.target.value)}>{dimensions.map(key=><option key={key}>{key}</option>)}</select>}
    {!expense&&available.length>0&&<select aria-label="Breakdown measure" value={metric} onChange={e=>setMeasure(e.target.value)}>{available.map(key=><option key={key}>{key}</option>)}</select>}</div></div>
    <GroupChart rows={rows} metric={metric} currency={monetary.includes(metric)?result.currency:null}/>
    {rows.some(row=>row[metric]!=null)&&<div className="table-scroll"><table className="data-table"><thead><tr><th>{dimension}</th><th>{metric}</th></tr></thead>
      <tbody>{rows.filter(row=>row[metric]!=null).sort((a,b)=>Number(b[metric])-Number(a[metric])).slice(0,10).map(row=><tr key={row.label}><td>{row.label}</td><td>{format(Number(row[metric]),monetary.includes(metric)?result.currency:null)}</td></tr>)}</tbody></table></div>}
  </section>;
}

function Predictions({result}:{result:Analytics}) {
  const choices=Object.keys(result.forecasts);
  const [picked,setPicked]=useState("");
  const metric=choices.includes(picked)?picked:choices[0]||"revenue";
  return <div className="stack">
    <section className="card section-card"><div className="panel-head"><div><h2>Three-month forecast</h2><p>Model estimates and approximate uncertainty for the selected measure</p></div>
      {choices.length>0&&<select aria-label="Forecast measure" value={metric} onChange={e=>setPicked(e.target.value)}>{choices.map(key=><option key={key} value={key}>{result.metrics[key]?.label||key}</option>)}</select>}</div>
      <ForecastChart result={result} metric={metric}/>
    </section>
    <section className="card section-card"><h2>Customer churn</h2><p className="muted">{result.churn.reason}</p>{result.churn.status==="ready"&&<div className="summary-grid"><div><span>Model</span><strong>{result.churn.model}</strong></div>
      <div><span>Validation AUC</span><strong>{format(result.churn.auc)}</strong></div><div><span>Scored customers</span><strong>{format(result.churn.scored_customers)}</strong></div><div><span>Flagged for review</span><strong>{format(result.churn.high_risk)}</strong></div></div>}</section>
  </div>;
}

function Recommendations({result,expense=false}:{result:Analytics;expense?:boolean}) {
  const items=expense?result.recommendations.filter(item=>item.title.toLowerCase().includes("expense")):result.recommendations;
  if(!items.length)return <section className="card"><Empty title="No recommendations for this selection" message="New findings appear when the selected data supports a specific action."/></section>;
  return <div className="recommend-grid">{items.map(item=><article className="card section-card recommendation" key={item.title}>
    <div className="panel-head"><span className="insight-icon"><Sparkles size={19}/></span><span className="pill">{item.confidence} confidence</span></div><h2>{item.title}</h2><p>{item.problem}</p>
    <div className="evidence"><strong>Supporting data</strong><p>{item.evidence}</p></div><p>{item.explanation}</p><dl className="recommend-details"><div><dt>Suggested action</dt><dd>{item.action}</dd></div><div><dt>Expected benefit</dt><dd>{item.benefit}</dd></div><div><dt>Limitations</dt><dd>{item.limitations}</dd></div></dl>
  </article>)}</div>;
}

function Expenses({result}:{result:Analytics}) {
  const anomalies=result.anomalies.filter(item=>item.metric==="expense");
  return <div className="stack"><div className="split-grid"><TrendChart points={result.trends} keys={["expense"]} currency={result.currency}/>
    <section className="card section-card expense-total"><span className="metric-icon color-1"><Wallet size={19}/></span><h2>Total expenses</h2><strong>{format(result.metrics.expense?.value,result.currency)}</strong>
      <p>{result.metrics.expense?.reason||"Across the selected period"}</p><h3>Expense ratio</h3><p>{result.metrics.expense_ratio?.value!=null?`${format(result.metrics.expense_ratio.value)}% of revenue`:result.metrics.expense_ratio?.reason||"Not available – Required data columns are missing."}</p></section></div>
    <Breakdown result={result} expense/><section className="card section-card"><h2>Unusual spending</h2>{anomalies.length?<div className="table-scroll"><table className="data-table"><thead><tr><th>Period</th><th>Reported expenses</th><th>Historical median</th></tr></thead>
      <tbody>{anomalies.map(row=><tr key={row.period}><td>{row.period}</td><td>{format(row.value,result.currency)}</td><td>{format(row.baseline,result.currency)}</td></tr>)}</tbody></table></div>:<p className="muted">No unusual spending patterns were flagged for this selection.</p>}</section><Recommendations result={result} expense/>
  </div>;
}

function Explanation({version,filters}:{version:Version;filters:Filters}) {
  const [result,setResult]=useState<{explanation:string;computed:string}|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  async function summarize() {
    setBusy(true);setError("");
    try{setResult(await api(`/versions/${version.id}/recommendation-explanation`,json("POST",filters)));}
    catch(issue){setError(issue instanceof Error?issue.message:"Could not summarize recommendations.");}
    finally{setBusy(false);}
  }
  return <section className="card section-card"><h2>Recommendation summary</h2>
    {error&&<p className="error-box" role="alert">{error}</p>}
    {result&&<><p className="narrative">{result.explanation}</p>{result.explanation!==result.computed&&<details><summary>Computed evidence</summary><p className="narrative">{result.computed}</p></details>}</>}
    <Button variant="outline" disabled={busy} onClick={()=>void summarize()}><Sparkles size={16}/>{busy?"Generating…":"Summarize actions with AI"}</Button>
  </section>;
}

function AnalyticsPage({result,datasets}:{result:Analytics;datasets:Dataset[]}) {
  return <div className="stack"><Metrics result={result} datasets={datasets}/>
    {!!result.numeric_columns?.length&&<section className="card section-card"><div className="panel-head"><div><h2>Dataset measures</h2>
      <p>Numeric summaries from columns in the selected records.</p></div></div>
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Column</th><th>Values</th><th>Missing</th><th>Minimum</th><th>Average</th><th>Maximum</th></tr></thead>
        <tbody>{result.numeric_columns.map(column=><tr key={column.name}><td><strong>{column.name}</strong></td><td>{format(column.count)}</td><td>{format(column.missing)}</td>
          <td>{format(column.minimum)}</td><td>{format(column.average)}</td><td>{format(column.maximum)}</td></tr>)}</tbody></table></div>
    </section>}
    <TrendChart points={result.trends} currency={result.currency}/><Breakdown result={result}/>
    <section className="card section-card"><h2>Calculated measures</h2><div className="table-scroll"><table className="data-table"><thead><tr><th>Metric</th><th>Value</th><th>Notes</th></tr></thead>
      <tbody>{Object.entries(result.metrics).map(([key,row])=><tr key={key}><td>{row.label}</td><td>{format(row.value,monetary.includes(key)?result.currency:null)}{row.value!=null&&["margin","growth","expense_ratio","retention","conversion_rate","customer_growth"].includes(key)?"%":""}</td><td>{row.reason||"—"}</td></tr>)}</tbody></table></div>
      <ul className="limitations">{result.limitations.map(item=><li key={item}>{item}</li>)}</ul>
    </section></div>;
}

const questions=["What is my total revenue?","Which month had the highest revenue?","Why did expenses increase?","What is the revenue forecast?"];

function Analyst({result,version,filters,real,editable}:{result:Analytics;version?:Version;filters:Filters;real:boolean;editable:boolean}) {
  const [history,setHistory]=useState<ChatMessage[]>([]);
  const [question,setQuestion]=useState("");
  const [error,setError]=useState("");
  const [sending,setSending]=useState(false);
  const scroller=useRef<HTMLDivElement>(null);
  const prompts=real&&result.metrics.revenue?.value==null
    ? [...(result.metrics.stock?.value!=null?["What is my reported stock?"]:[]),
       ...(result.numeric_columns||[]).slice(0,3).map(column=>`What is the average for ${column.name}?`)]
    : questions;
  useEffect(()=>{
    let active=true;
    if(real&&version?.status==="ready")void api<ChatMessage[]>(`/chat/${version.id}`).then(rows=>{if(active)setHistory(rows);}).catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[real,version]);
  useEffect(()=>{if(scroller.current)scroller.current.scrollTop=scroller.current.scrollHeight;},[history]);
  async function ask(raw:string) {
    const text=raw.trim();
    if(text.length<2||sending||!editable)return;
    setSending(true);setError("");
    try{
      if(real){
        const rows=await api<ChatMessage[]>("/chat",json("POST",{...filters,version_id:version?.id,question:text}));
        setHistory(previous=>[...previous,...rows]);
      }else{
        const input=text.toLowerCase();
        const metric=input.includes("expense")?"expense":input.includes("profit")?"profit":"revenue";
        const value=result.metrics[metric]?.value;
        let reply="Try asking about total revenue, peak revenue, an expense increase or the sample forecast.";
        let table:ChatMessage["evidence"]["table"];
        if(input.includes("forecast")||input.includes("predict")){
          const forecast=result.forecasts[metric];
          reply=forecast?.points?`The sample ${metric} forecast uses a ${forecast.model?.toLowerCase()} model. ${forecast.reason}`:forecast?.reason||"There is no forecast for this sample selection.";
          table=forecast?.points?.map(point=>({period:point.period,estimate:point.value,lower:point.lower,upper:point.upper}));
        }else if(input.includes("highest")||input.includes("best")){
          const best=result.trends.filter(row=>row[metric]!=null).sort((a,b)=>Number(b[metric])-Number(a[metric]))[0];
          reply=best?`${best.period} had the highest sample ${metric}, at ${format(Number(best[metric]),result.currency)}.`:"The sample has no comparable monthly records for this measure.";
        }else if(input.includes("why")||input.includes("increase")){
          const finding=result.recommendations[0];
          reply=finding?`${finding.evidence} ${finding.action} ${finding.limitations}`:"The current selection does not provide enough evidence to explain an expense increase.";
        }else if(input.includes("total")||input.includes("revenue")||input.includes("profit")||input.includes("expense")){
          reply=value!=null?`${result.metrics[metric].label} is ${format(value,result.currency)} across the selected sample records.`:"That measure is unavailable for the sample selection.";
        }
        const id=String(Date.now());
        setHistory(previous=>[...previous,{id:id+"u", role:"user",content:text,evidence:{}},{id:id+"a",role:"assistant",content:reply,evidence:{table,currency:result.currency??undefined,currency_columns:["estimate","lower","upper"]}}]);
      }
      setQuestion("");
    }catch(error){setError(error instanceof Error?error.message:"Could not answer this question.");}
    finally{setSending(false);}
  }
  if(!version||version.status!=="ready")return <section className="card"><Empty title="Select a ready dataset" message="The analyst uses computed results from your selected dataset." /></section>;
  return <section className="card chat">
    <header className="chat-header"><span className="insight-icon"><Sparkles size={20}/></span><div><h2>BizMind Analyst</h2><p>{version.filename}</p></div><span className="pill">{real?"Workspace data":"Sample data"}</span></header>
    <div className="chat-scroll" ref={scroller} aria-live="polite">
      {!history.length?<div className="chat-empty"><div className="empty-icon"><Sparkles size={25}/></div><h3>What would you like to explore?</h3><p>Ask about performance, trends, forecasts or recommendations.</p>
      {editable&&<div className="suggestions">{prompts.map(item=><button key={item} onClick={()=>void ask(item)}>{item}<ArrowUpRight size={14}/></button>)}</div>}</div>:
      history.map(row=><article key={row.id} className={`message ${row.role}`}><strong>{row.role==="assistant"?"BizMind Analyst":"You"}</strong><p>{row.content}</p>
        {row.evidence.computed_answer&&row.evidence.computed_answer!==row.content&&<details><summary>Computed answer</summary><p>{row.evidence.computed_answer}</p></details>}
        {!!row.evidence.table?.length&&<div className="table-scroll"><table className="data-table"><thead><tr>{Object.keys(row.evidence.table[0]).map(key=><th key={key}>{key}</th>)}</tr></thead><tbody>
          {row.evidence.table.map((entry,i)=><tr key={i}>{Object.entries(entry).map(([key,value])=><td key={key}>{typeof value==="number"?format(value,row.evidence.currency_columns?.includes(key)?row.evidence.currency:null):value??"—"}</td>)}</tr>)}</tbody></table></div>}
      </article>)}
    </div>
    {error&&<p className="error-box" role="alert">{error}</p>}
    {editable?<form className="chat-input" onSubmit={e=>{e.preventDefault();void ask(question);}}><input aria-label="Ask a question" placeholder="Ask a question about your data…" value={question} onChange={e=>setQuestion(e.target.value)} maxLength={1200}/><Button aria-label="Send question" type="submit" disabled={sending||question.trim().length<2}><Send size={17}/></Button></form>
      : <p className="muted chat-input">Your role can view saved conversations.</p>}
  </section>;
}

export function Workspace() {
  const [person,setPerson]=useState<Person|null>(null);
  const [access,setAccess]=useState<AccessMode|null>(null);
  const [token,setToken]=useState("");
  const [page,setPage]=useState<Page>("overview");
  const [snapshot,setSnapshot]=useState<WorkspaceSnapshot|null>(null);
  const [workspaceError,setWorkspaceError]=useState("");
  const refreshGeneration=useRef(0);
  const [demoInbox,setDemoInbox]=useState(demoNotices);
  const [selected,setSelected]=useState("");
  const [filters,setFilters]=useState<Filters>(blankFilters);
  const [modal,setModal]=useState<Modal>(null);
  const [uploadTarget,setUploadTarget]=useState("");
  const [mobile,setMobile]=useState(false);
  const navToggle=useRef<HTMLButtonElement>(null);
  const sidebar=useRef<HTMLElement>(null);
  const main=useRef<HTMLElement>(null);
  const [accountMenu,setAccountMenu]=useState(false);
  const [busy,setBusy]=useState(false);
  const [feedback,setFeedback]=useState<{message:string;error:boolean}|null>(null);
  const [analytics,setAnalytics]=useState<{key:string;result:Analytics}|null>(null);
  const [analyticsRetry,setAnalyticsRetry]=useState(0);
  const [analyticsError,setAnalyticsError]=useState<{key:string;message:string}|null>(null);
  const real=!!person;
  const presentationDemo=person?.company?.profile.workspace_type==="Presentation demo";
  const editable=!person||["owner","company_admin","analyst"].includes(person.role);
  const list=real?snapshot?.datasets||[]:demoDatasets;
  const categoryList=real?snapshot?.categories||[]:demoCategories;
  const inbox=real?snapshot?.notifications||[]:demoInbox;
  const incoming=inbox.filter(item=>!item.read).length;
  const versions=list.flatMap(d=>d.versions);
  const version=versions.find(v=>v.id===selected)||versions.find(v=>v.status==="ready")||versions[0];
  const current=list.find(d=>d.id===version?.dataset_id);
  const queryKey=JSON.stringify([version?.id,filters]);
  const result=real?(analytics?.key===queryKey?analytics.result:null):(version?demoAnalytics(version.id,filters):null);
  const info=pages.find(item=>item.id===page)||pages[0];

  const refreshPerson=useCallback(async()=>{setPerson(await api<Person>("/auth/me"));},[]);
  const refresh=useCallback(async(signal?:AbortSignal)=>{
    const generation=++refreshGeneration.current;
    try {
      const data=await api<WorkspaceSnapshot>("/workspace",{signal});
      if(generation===refreshGeneration.current&&!signal?.aborted){setSnapshot(data);setWorkspaceError("");}
    } catch(error) {
      if(generation!==refreshGeneration.current||signal?.aborted)return;
      if(error instanceof ApiError&&[401,403].includes(error.status)){
        setSnapshot(null);setAnalytics(null);setPerson(null);setSelected("");setFilters(blankFilters);setModal(null);setAccess("login");
      }
      setWorkspaceError(error instanceof Error?error.message:"Could not refresh your workspace.");
    }
  },[]);
  useEffect(()=>{
    const params=new URLSearchParams(window.location.search);
    const fragment=new URLSearchParams(window.location.hash.slice(1));
    const action=fragment.get("action")||params.get("action");
    const secret=fragment.get("token")||params.get("token");
    if(secret&&["verify","reset","invite"].includes(action||"")){
      setToken(secret);setAccess(action as AccessMode);
      const section=fragment.has("token")?"":window.location.hash;
      window.history.replaceState(null,"",window.location.pathname+section);
    }else if(action==="login"||action==="register"){
      setAccess(action);
      window.history.replaceState(null,"",window.location.pathname+window.location.hash);
    }
    const sync=()=>{const hash=window.location.hash.slice(1);if(pages.some(item=>item.id===hash))setPage(hash as Page);else setPage("overview");};
    sync();window.addEventListener("hashchange",sync);
    if(workspaceApiAvailable)void refreshPerson().catch(error=>{if(error instanceof ApiError&&![401,403].includes(error.status))setFeedback({message:error.message,error:true});});
    return()=>window.removeEventListener("hashchange",sync);
  },[refreshPerson]);
  const companyId=person?.company?.id;
  useEffect(()=>{
    if(!companyId)return;
    const controller=new AbortController();
    void refresh(controller.signal);
    return()=>controller.abort();
  },[companyId,refresh]);
  const pending=real&&(versions.some(v=>v.status==="queued")||Boolean(snapshot?.reports.some(r=>r.status==="queued")));
  useEffect(()=>{
    if(!pending)return;
    const controller=new AbortController();
    let timer:number;
    async function poll(){
      if(!document.hidden)await refresh(controller.signal);
      if(!controller.signal.aborted)timer=window.setTimeout(poll,3000);
    }
    timer=window.setTimeout(poll,3000);
    return()=>{controller.abort();window.clearTimeout(timer);};
  },[pending,refresh]);
  useEffect(()=>{
    if(!real||version?.status!=="ready"||!filteredPages.includes(page))return;
    const controller=new AbortController();
    void api<Analytics>(`/versions/${version.id}/analytics`,{...json("POST",filters),signal:controller.signal})
      .then(data=>{if(!controller.signal.aborted){setAnalytics({key:queryKey,result:data});setAnalyticsError(null);}})
      .catch(error=>{if(!controller.signal.aborted)setAnalyticsError({key:queryKey,message:error.message});});
    return()=>controller.abort();
  },[real,version?.id,version?.status,filters,queryKey,page,analyticsRetry]);
  useEffect(()=>{
    if(!feedback||feedback.error)return;
    const timer=window.setTimeout(()=>setFeedback(null),4500);
    return()=>window.clearTimeout(timer);
  },[feedback]);
  useEffect(()=>{
    if(!mobile)return;
    sidebar.current?.querySelector<HTMLElement>('nav [aria-current="page"]')?.focus();
    function onEscape(event:KeyboardEvent){
      if(event.key==="Escape"){setMobile(false);navToggle.current?.focus();}
    }
    window.addEventListener("keydown",onEscape);
    return()=>window.removeEventListener("keydown",onEscape);
  },[mobile]);

  function navigate(next:Page) {
    setPage(next);setMobile(false);setAccountMenu(false);
    if(window.location.hash!==`#${next}`)window.location.hash=next;
    window.scrollTo({top:0});
    if(mobile)main.current?.focus();
  }
  function choose(id:string,to?:Page) {
    setSelected(id);setFilters(blankFilters);
    if(to)navigate(to);
  }
  function openDataset(id:string) {
    choose(id,"datasets");
    window.requestAnimationFrame(()=>document.getElementById("dataset-details")?.focus());
  }
  async function run(fn:()=>Promise<unknown>,success?:string) {
    setBusy(true);setFeedback(null);
    try{await fn();if(success)setFeedback({message:success,error:false});return true;}
    catch(error){setFeedback({message:error instanceof Error?error.message:"The action failed. Try again.",error:true});return false;}
    finally{setBusy(false);}
  }
  async function logout() {
    await run(async()=>{
      await api("/auth/logout",json("POST"));
      refreshGeneration.current++;
      setPerson(null);setSnapshot(null);setWorkspaceError("");setAnalytics(null);setSelected("");setFilters(blankFilters);navigate("overview");
    });
  }
  function upload(target="") {
    setUploadTarget(target);setModal("upload");
  }
  function markRead(id:string) {
    if(!real){setDemoInbox(previous=>previous.map(item=>item.id===id?{...item,read:true}:item));return;}
    void run(async()=>{await api(`/notifications/${id}/read`,json("POST"));await refresh();});
  }
  const feedbackNode=feedback&&<div className={`toast ${feedback.error?"toast-error":""}`} role={feedback.error?"alert":"status"}>{feedback.error?<CircleAlert size={18}/>:<Check size={18}/>}<span>{feedback.message}</span><button className="icon-button" aria-label="Dismiss message" onClick={()=>setFeedback(null)}><X size={17}/></button></div>;

  if(access)return <Access key={access} mode={access} token={token} onMode={setAccess} onClose={()=>setAccess(null)} onLogin={async()=>{await refreshPerson();setAccess(null);choose("","overview");}}/>;
  if(person?.role==="platform_admin")return <><AdminPanel onLogout={()=>void logout()} run={run} busy={busy}/>{feedbackNode}</>;

  const loading=Boolean(companyId&&!snapshot&&!workspaceError)||(real&&version?.status==="ready"&&filteredPages.includes(page)&&!result&&analyticsError?.key!==queryKey);
  const readyPage=(!version||version.status!=="ready")&&["analytics","predictions","expenses","recommendations","analyst"].includes(page);
  const chooser=version&&current&&scopedPages.includes(page)&&<DatasetScope datasets={list} dataset={current} version={version}
    filters={filters} canFilter={filteredPages.includes(page)} onSelect={choose} onFilter={()=>setModal("filters")} onChangeFilters={setFilters}/>;

  return <div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={event=>{event.preventDefault();main.current?.focus();}}>Skip to main content</a>
    {mobile&&<button className="mobile-scrim" tabIndex={-1} aria-label="Close navigation" onClick={()=>{setMobile(false);navToggle.current?.focus();}}/>}
    <aside id="workspace-sidebar" ref={sidebar} className={`sidebar ${mobile?"mobile-open":""}`}><Brand/>
      <div className="workspace-switch"><span className="workspace-avatar">{person?.company?.name.slice(0,1).toUpperCase()||"S"}</span>
        <div><strong>{person?.company?.name||"Studio North"}</strong><small>{presentationDemo?"Presentation demo":real?"Company workspace":"Sample workspace"}</small></div>
      </div>
      <nav aria-label="Main navigation">{["Workspace","Intelligence","Management"].map(group=><div className="nav-section" key={group}><div className="nav-heading">{group}</div>
        {pages.filter(item=>item.group===group).map(({id,label,icon:Icon})=><a key={id} href={`#${id}`} aria-current={page===id?"page":undefined}
          className={page===id?"nav-active":""} onClick={e=>{e.preventDefault();navigate(id);}}><Icon size={18} strokeWidth={1.8}/><span>{label}</span>{id==="notifications"&&incoming>0&&<small>{incoming}</small>}</a>)}</div>)}</nav>
      <div className="sidebar-bottom"><button className="profile-button" onClick={()=>setAccountMenu(!accountMenu)} aria-expanded={accountMenu}>
        <span className="profile-avatar">{person?person.name.split(/\s+/).slice(0,2).map(n=>n[0]).join("").toUpperCase():"SN"}</span><span><strong>{person?.name||"Studio North"}</strong><small>{person?roleText(person.role):"Sample account"}</small></span><ChevronsUpDown size={16}/></button>
        {accountMenu&&<div className="account-menu">{real?<button onClick={()=>void logout()}>Sign out</button>:<><button onClick={()=>setAccess("login")}>Sign in</button><button onClick={()=>setAccess("register")}>Register a company</button></>}</div>}</div>
    </aside>
    <div className="main-shell"><header className="topbar">
      <div className="breadcrumbs"><button ref={navToggle} className="icon-button menu-toggle" aria-label="Open navigation" aria-controls="workspace-sidebar" aria-expanded={mobile} onClick={()=>setMobile(true)}><Menu size={22}/></button><span>Workspace</span><ChevronRight size={14}/><strong>{info.label}</strong></div>
      <div className="top-actions">{(!real||presentationDemo)&&<span className="sample-label"><i/>{presentationDemo?"Presentation demo":"Sample data"}</span>}<button className="icon-button notification-button" aria-label={`Notifications${incoming?`, ${incoming} unread`:""}`} onClick={()=>navigate("notifications")}><Bell size={20}/>{incoming>0&&<i/>}</button>
        {!real&&<Button variant="outline" onClick={()=>setAccess("login")}><LogIn size={16}/><span>Sign in</span></Button>}
        {real&&<span className="top-avatar" title={person.name}>{person.name[0]?.toUpperCase()}</span>}</div>
    </header>
    <main ref={main} tabIndex={-1} className="content" id="main-content">
      <div className="page-head"><div><h1>{page==="overview"?"Business overview":info.label}</h1><p>{info.description}</p></div>
        <div className="action-row">{page==="overview"&&<Button variant="outline" onClick={()=>navigate("reports")}><ArrowDownToLine size={16}/>Reports</Button>}
        {editable&&workspaceApiAvailable&&["overview","datasets"].includes(page)&&<Button onClick={()=>upload()}><Plus size={18}/>Upload dataset</Button>}
        {page==="datasets"&&real&&editable&&<Button variant="outline" onClick={()=>setModal("category")}>New category</Button>}
        {page==="datasets"&&!real&&<Button variant="outline" onClick={downloadDemoSales}><ArrowDownToLine size={16}/>Sample CSV</Button>}</div>
      </div>
      {page==="overview"&&<Welcome name={person?.name} demo={!real} hasData={versions.some(v=>v.status==="ready")} action={()=>navigate("datasets")} onAnalyst={()=>navigate("analyst")}/>}
      {chooser}
      {page==="overview"&&(!real||snapshot)&&<div className="workspace-summary" aria-label="Workspace totals">
        <span><Database size={14}/><strong>{format(list.length)}</strong> datasets</span>
        <span><Check size={14}/><strong>{format(list.reduce((sum,dataset)=>sum+(dataset.versions.find(item=>item.status==="ready")?.quality.processed||0),0))}</strong> records processed</span>
        <span><Activity size={14}/><strong>{format(versions.filter(item=>item.status==="queued").length)}</strong> queued jobs</span>
      </div>}
      {real&&workspaceError&&<div className="workspace-alert error-box" role="alert"><span>{workspaceError}</span><Button variant="outline" onClick={()=>{setWorkspaceError("");void refresh();}}><RotateCw size={15}/>Retry</Button></div>}
      {analyticsError?.key===queryKey&&filteredPages.includes(page)&&<div className="workspace-alert error-box" role="alert"><span>{analyticsError.message}</span><Button variant="outline" onClick={()=>{setAnalyticsError(null);setAnalyticsRetry(index=>index+1);}}><RotateCw size={15}/>Retry analysis</Button></div>}
      {loading?<section className="card workspace-loading" role="status" aria-live="polite"><Activity size={20}/> Loading {snapshot?"dataset analysis":"workspace data"}…</section>:
        real&&!snapshot?null:
        result?.rows===0&&Object.values(filters).some(Boolean)&&filteredPages.includes(page)&&page!=="reports"?
          <section className="card"><Empty title="No records match these filters" message="Choose a wider reporting period or clear the category and segment filters.">
            <Button variant="outline" onClick={()=>setFilters(blankFilters)}>Clear filters</Button></Empty></section>:
        readyPage ? <section className="card"><Empty title={version?.status==="queued"?"Dataset is processing":version?.status==="failed"?"Dataset needs attention":"No processed dataset selected"}
          message={version?.status==="queued"?"This view will update when processing completes.":version?.status==="failed"?"Review the validation error in Datasets, then retry processing.":"Choose a ready dataset to use this view."}>
          <Button variant="outline" onClick={()=>navigate("datasets")}>Open datasets <ArrowRight size={16}/></Button>
          {editable&&!version&&<Button onClick={()=>upload()}><UploadCloud size={16}/>Upload a dataset</Button>}</Empty></section> :
        page==="overview" ? <>
          <Metrics result={result} datasets={list}/>
          <div className="overview-grid">
            {result&&!result.trends.length&&Object.values(result.groups).some(rows=>rows.length>0)
              ? <Breakdown result={result}/> : <TrendChart points={result?.trends||[]} currency={result?.currency}/>}
            <QualityCard quality={version?.quality} onOpen={()=>navigate("quality")}/>
          </div>
          <div className="overview-grid bottom-grid"><section className="card recent-card"><div className="panel-head"><div><h2>Recent datasets</h2><p>Latest files in your workspace</p></div><button className="link-button" onClick={()=>navigate("datasets")}>View all <ArrowRight size={16}/></button></div>
            <DatasetTable datasets={list} categories={categoryList} onSelect={openDataset}/></section>
            <section className="card section-card insight-card"><div className="panel-head"><div><h2>AI insights</h2><p>Findings from selected data</p></div><span className="insight-icon"><Sparkles size={17}/></span></div>
              {result?.recommendations[0]?<><div className="insight-message"><strong>{result.recommendations[0].title}</strong><p>{result.recommendations[0].problem}</p></div>
              <button className="link-button" onClick={()=>navigate("recommendations")}>Explore recommendation <ArrowUpRight size={16}/></button></>:<p className="muted">Insights appear when the selected data supports an action.</p>}
              {Object.values(result?.forecasts||{}).some(item=>item.status==="ready")&&<button className="link-button" onClick={()=>navigate("predictions")}>Review latest forecast <ArrowUpRight size={16}/></button>}
            </section></div>
        </> : page==="datasets" ? <div className="stack"><section className="card recent-card"><div className="panel-head"><div><h2>Dataset library</h2><p>{list.length} {list.length===1?"dataset":"datasets"} in this workspace</p></div></div>
          <DatasetTable datasets={list} categories={categoryList} detailed selectedId={current?.id} onSelect={openDataset}/></section>
          {current&&version&&<DatasetDetails key={version.id} dataset={current} version={version} categories={categoryList} roles={snapshot?.mappings||[]} editable={real&&editable} busy={busy} run={run} refresh={refresh} onUpload={()=>upload(current.id)}/>}
          <RelationshipsPanel real={real} datasets={list} editable={real&&editable} busy={busy} run={run}/>
        </div> : page==="quality" ? <QualityPanel version={version} onDatasets={()=>navigate("datasets")}/> :
        page==="analytics"&&result ? <AnalyticsPage result={result} datasets={list}/> :
        page==="predictions"&&result ? <Predictions result={result}/> :
        page==="expenses"&&result ? <Expenses result={result}/> :
        page==="recommendations"&&result ? <div className="stack"><Recommendations result={result}/>
          {person?.company?.llm_enabled&&editable&&result.recommendations.length>0&&version&&<Explanation key={queryKey} version={version} filters={filters}/>}</div> :
        page==="analyst"&&(result||(!loading&&version)) ? <Analyst key={version?.id} result={result||emptyResult} version={version} filters={filters} real={real} editable={editable}/> :
        page==="reports" ? <ReportsPanel reports={snapshot?.reports||[]} version={version} datasets={list} filters={filters} editable={real&&editable} busy={busy} run={run} refresh={refresh}/> :
        page==="notifications" ? <NotificationsPanel notices={inbox} onRead={markRead}/> :
        page==="settings" ? person ? <SettingsPanel person={person} busy={busy} run={run} refresh={refreshPerson}/> : <section className="card"><Empty title="Manage your company workspace" message="Sign in or register to manage company details, members and AI settings."><Button onClick={()=>setAccess("register")}>Register a company <ArrowRight size={16}/></Button></Empty></section> : null}
      <footer className="app-footer"><span>BizMind AI</span><span>{real?"Company workspace":"Sample workspace"}</span></footer>
    </main></div>
    {modal&&<Dialog title={modal==="upload"?"Upload dataset":modal==="category"?"Create dataset category":"Filter selected data"} onClose={()=>setModal(null)}>
      {modal==="upload"?(real?<UploadForm datasets={list} categories={categoryList} target={uploadTarget} busy={busy} onSubmit={async form=>{
        const ok=await run(async()=>{const uploaded=await api<Version[]>("/datasets/upload",{method:"POST",body:form});await refresh();choose(uploaded[0]?.id||"","datasets");},"Upload received");
        if(ok)setModal(null);return ok;
      }}/>:<div className="stack"><p className="muted">Register a company or sign in to upload files and generate private analytics.</p><Button onClick={()=>{setModal(null);setAccess("register");}}>Register a company <ArrowRight size={16}/></Button><Button variant="outline" onClick={()=>{setModal(null);setAccess("login");}}>Sign in</Button></div>):
        modal==="category"?(real?<form className="stack" onSubmit={e=>{e.preventDefault();const form=Object.fromEntries(new FormData(e.currentTarget));void run(async()=>{await api("/categories",json("POST",form));await refresh();setModal(null);},"Category created");}}><label>Category name<input autoFocus name="name" required maxLength={80}/></label><Button type="submit" disabled={busy}>Create category</Button></form>:<div className="stack"><p className="muted">Sign in to manage your dataset categories.</p><Button onClick={()=>{setModal(null);setAccess("login");}}>Sign in</Button></div>):
        version&&<AnalysisFilters version={version} filters={filters} result={result} onApply={next=>{setFilters(next);setModal(null);}}/>}
      {feedback?.error&&<p className="error-box" role="alert">{feedback.message}</p>}
    </Dialog>}
    {feedbackNode}
  </div>;
}
