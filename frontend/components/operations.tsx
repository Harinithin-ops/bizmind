"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ArrowDownToLine, ArrowUpRight, Bell, FileSpreadsheet, Link2, Pencil, Plus, RotateCw, ShieldCheck, UploadCloud, X } from "lucide-react";
import { api, asDate, Category, Company, Dataset, fileHref, Filters, format, healthHref, json, Member, Notice, Person, Relation, Relations, Report, Version } from "@/lib/api";
import { Button } from "./ui/button";
import { Empty, QualityCard } from "./charts";
import { Brand } from "./access";

type Run = (fn:()=>Promise<unknown>,success?:string)=>Promise<boolean>;
export const statusText = (value:string)=>({ready:"Ready",queued:"Queued",approved:"Approved",pending:"Pending review",needs_info:"Needs information",failed:"Failed",rejected:"Rejected",suspended:"Suspended"}[value]||value);
export const roleText = (value:string)=>({owner:"Company owner",company_admin:"Company admin",platform_admin:"Platform admin",analyst:"Analyst",viewer:"Viewer"}[value]||value);

export function Status({value}:{value:string}) {
  return <span className={`status status-${value}`}><i/>{statusText(value)}</span>;
}
export function FileMark() {return <span className="file-mark"><FileSpreadsheet size={19} strokeWidth={1.75}/></span>;}
export function DatasetTable({datasets,categories,onSelect,selectedId,detailed=false}:{datasets:Dataset[];categories:Category[];onSelect:(id:string)=>void;selectedId?:string;detailed?:boolean}) {
  const [sort,setSort] = useState<"date"|"name">("date");
  const [query,setQuery] = useState("");
  const [status,setStatus] = useState("");
  const term=query.trim().toLowerCase();
  const rows = datasets.filter(d=>(!status||(d.versions[0]?.status||"queued")===status)
    && (d.name.toLowerCase().includes(term) || d.versions.some(v=>v.filename.toLowerCase().includes(term))))
    .sort((a,b)=>sort==="name"?a.name.localeCompare(b.name):(b.versions[0]?.created_at||b.created_at).localeCompare(a.versions[0]?.created_at||a.created_at));
  if (!datasets.length) return <Empty title="No datasets yet" message="Upload a CSV or Excel file to start analyzing your business." />;
  return <>{detailed && <div className="table-filters"><input type="search" aria-label="Search datasets" placeholder="Search datasets…" value={query} onChange={e=>setQuery(e.target.value)}/>
    <div className="action-row"><label>Status<select value={status} onChange={e=>setStatus(e.target.value)}><option value="">All</option><option value="ready">Ready</option><option value="queued">Queued</option><option value="failed">Failed</option></select></label>
    <label>Sort by<select value={sort} onChange={e=>setSort(e.target.value as typeof sort)}><option value="date">Latest upload</option><option value="name">Name</option></select></label></div></div>}
    {rows.length?<div className="table-scroll"><table className="data-table"><thead><tr><th>Dataset</th><th>Category</th><th>Records</th><th>Uploaded</th><th>Status</th><th><span className="sr-only">Open dataset</span></th></tr></thead>
      <tbody>{rows.slice(0,detailed?rows.length:4).map(d=>{const v=d.versions[0];return <tr key={d.id} className={selectedId===d.id?"dataset-selected":undefined}><td><button className="file-title" aria-current={selectedId===d.id?"true":undefined} onClick={()=>onSelect(v?.id||"")}><FileMark/><span><strong>{d.name}</strong><small>{v?.filename || "No file"}</small></span></button></td>
      <td>{categories.find(c=>c.id===d.category_id)?.name || "Uncategorized"}</td><td>{format(v?.quality.processed)}</td><td>{asDate(v?.created_at||d.created_at)}</td><td><Status value={v?.status||"queued"}/></td>
      <td><button title={`Open ${d.name}`} aria-label={`Open ${d.name}`} className="icon-button" onClick={()=>onSelect(v?.id||"")}><ArrowUpRight size={17}/></button></td></tr>;})}</tbody></table></div>
      : <Empty title="No matching datasets" message="Change the search or status filter."><Button variant="outline" onClick={()=>{setQuery("");setStatus("");}}>Clear filters</Button></Empty>}</>;
}

export function UploadForm({datasets,categories,target,busy,onSubmit}:{datasets:Dataset[];categories:Category[];target?:string;busy:boolean;onSubmit:(form:FormData)=>Promise<boolean>}) {
  const [files,setFiles] = useState<File[]>([]);
  const [selected,setSelected] = useState(target||"");
  const [error,setError] = useState("");
  const [drag,setDrag] = useState(false);
  function select(next:File[]) {
    setError("");
    if(next.length>(selected?1:5) || next.some(file=>!file.size||file.size>10*1024*1024||!/\.(csv|xls|xlsx)$/i.test(file.name))){
      setError(selected?"Choose one CSV or Excel file up to 10 MB.":"Choose up to five CSV or Excel files, each up to 10 MB.");return;
    }
    setFiles(next);
  }
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!files.length){setError("Select at least one dataset file.");return;}
    const form = new FormData(event.currentTarget);
    for (const key of ["dataset_id","category_id"]) if(!form.get(key))form.delete(key);
    for(const file of files)form.append("files",file);
    await onSubmit(form);
  }
  return <form className="stack" onSubmit={submit}>
    <label>Upload into<select name="dataset_id" value={selected} onChange={e=>{setSelected(e.target.value);setFiles([]);}}><option value="">New dataset</option>{datasets.map(d=><option key={d.id} value={d.id}>New version of {d.name}</option>)}</select></label>
    {!selected && <label>Category<select name="category_id"><option value="">Uncategorized</option>{categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>}
    <label className={`dropzone ${drag?"drag":""}`} onDragOver={e=>{e.preventDefault();setDrag(true);}} onDragLeave={()=>setDrag(false)}
      onDrop={e=>{e.preventDefault();setDrag(false);select(Array.from(e.dataTransfer.files));}}>
      <UploadCloud size={26}/><strong>Choose files or drag and drop</strong><span>CSV, XLS or XLSX · up to 10 MB each</span>
      <input aria-label="Select dataset files" type="file" accept=".csv,.xls,.xlsx" multiple={!selected} onChange={e=>{select(Array.from(e.target.files||[]));e.target.value="";}}/>
    </label>
    {!!files.length && <div className="selected-files">{files.map((file,i)=><button type="button" aria-label={`Remove ${file.name}`} key={`${file.name}-${i}`}
      onClick={()=>setFiles(current=>current.filter((_,index)=>index!==i))}>{file.name}<X size={13}/></button>)}</div>}
    {error && <div className="error-box" role="alert">{error}</div>}
    <Button type="submit" disabled={busy||!files.length}><UploadCloud size={17}/>{busy?"Uploading…":"Upload and process"}</Button>
  </form>;
}

export function DatasetDetails({dataset,version,categories,roles,editable,busy,run,refresh,onUpload}:{dataset:Dataset;version:Version;categories:Category[];roles:string[];editable:boolean;busy:boolean;run:Run;refresh:()=>Promise<void>;onUpload:()=>void}) {
  const [edit,setEdit] = useState(false);
  const [remap,setRemap] = useState(false);
  async function operation(fn:()=>Promise<unknown>,message:string,close:()=>void) {
    if(await run(async()=>{await fn();await refresh();},message)) close();
  }
  return <section className="card section-card" id="dataset-details" tabIndex={-1}><div className="panel-head"><div><h2>{dataset.name}</h2><p>{dataset.description||version.filename}</p></div><Status value={version.status}/></div>
    <div className="action-row">
      {editable && <><Button variant="outline" onClick={()=>setEdit(!edit)}><Pencil size={15}/> Edit details</Button>
      <Button variant="outline" onClick={onUpload}><UploadCloud size={15}/> Upload version</Button>
      <a className="button button-outline" href={fileHref(`/versions/${version.id}/original`)}><ArrowDownToLine size={15}/> Original file</a>
      {version.status==="failed"&&<Button variant="outline" disabled={busy} onClick={()=>operation(()=>api(`/versions/${version.id}/retry`,json("POST")),"Processing queued",()=>{})}><RotateCw size={15}/>Retry</Button>}</>}
    </div>
    {version.error && <p className="error-box">{version.error}</p>}
    {edit && <form className="stack inline-edit" onSubmit={e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget));void operation(()=>api(`/datasets/${dataset.id}`,json("PATCH",{...data,category_id:data.category_id||null})),"Dataset updated",()=>setEdit(false));}}>
      <label>Name<input name="name" defaultValue={dataset.name} required maxLength={150}/></label>
      <label>Description<textarea name="description" defaultValue={dataset.description} maxLength={2000}/></label>
      <label>Category<select name="category_id" defaultValue={dataset.category_id||""}><option value="">Uncategorized</option>{categories.map(c=><option value={c.id} key={c.id}>{c.name}</option>)}</select></label>
      <Button type="submit" disabled={busy}>Save details</Button></form>}
    <h3>Detected schema</h3>
    {version.schema.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Column</th><th>Inferred type</th><th>Mapping</th><th>Missing</th><th>Invalid</th></tr></thead><tbody>
      {version.schema.map(column=><tr key={column.name}><td><strong>{column.name}</strong></td><td>{column.type}</td><td>{Object.keys(version.mappings).filter(role=>version.mappings[role]===column.name).join(", ")||"—"}</td><td>{column.missing}</td><td>{column.invalid}</td></tr>)}</tbody></table></div>
      : <p className="muted">Column types are available after processing finishes.</p>}
    {editable&&version.status!=="queued"&&<Button variant="outline" onClick={()=>setRemap(!remap)}><Pencil size={15}/> Correct mappings and cleaning</Button>}
    {remap&&<form className="stack inline-edit" onSubmit={e=>{
      e.preventDefault();const fields=new FormData(e.currentTarget);
      const sheet=String(fields.get("sheet")||"")||null;
      const sheetChanged = sheet !== (version.quality.sheet || null);
      const mappings=sheetChanged ? {} : Object.fromEntries(roles.flatMap(role=>{const value=String(fields.get(role)||"");return value==="__auto__"?[]:[[role,value||null]];}));
      const day=fields.get("day_first");
      void operation(()=>api(`/versions/${version.id}/remap`,json("POST",{mappings,sheet,day_first:day==="true"?true:day==="false"?false:null,drop_duplicates:fields.has("drop_duplicates")})),"Reprocessing queued",()=>setRemap(false));
    }}>
      <p className="muted">Changes create a new version. Choose automatic mapping when switching worksheets, then review the new schema.</p>
      {!!version.quality.sheets?.length&&<label>Worksheet<select name="sheet" defaultValue={version.quality.sheet}>{version.quality.sheets.map(sheet=><option key={sheet}>{sheet}</option>)}</select></label>}
      <label>Date order<select name="day_first" defaultValue={String(version.options.day_first??"")}><option value="">Flag ambiguous dates</option><option value="true">Day then month</option><option value="false">Month then day</option></select></label>
      <label className="checkbox-label"><input type="checkbox" name="drop_duplicates" defaultChecked={version.options.drop_duplicates}/> Remove duplicate records</label>
      <div className="form-grid">{roles.map(role=><label key={role}>{role.replaceAll("_"," ")}<select name={role} defaultValue={version.mappings[role]||"__auto__"}>
        <option value="__auto__">Automatic</option><option value="">Ignore</option>{version.schema.map(column=><option key={column.name}>{column.name}</option>)}</select></label>)}</div>
      <Button type="submit" disabled={busy}>Create processed version</Button>
    </form>}
  </section>;
}

export function RelationshipsPanel({real,datasets,editable,busy,run}:{real:boolean;datasets:Dataset[];editable:boolean;busy:boolean;run:Run}) {
  const [relations,setRelations]=useState<Relations>({confirmed:[],suggestions:[]});
  const [left,setLeft]=useState("");const [right,setRight]=useState("");
  const [error,setError]=useState("");
  const versions=datasets.flatMap(d=>d.versions.filter(v=>v.status==="ready").map(v=>({v,name:d.name})));
  const reload=async()=>setRelations(await api<Relations>("/relationships"));
  useEffect(()=>{if(real)void api<Relations>("/relationships").then(setRelations).catch(e=>setError(e.message));},[real,datasets]);
  function confirm(relation:Relation){
    const {left_id,right_id,left_column,right_column}=relation;
    return run(async()=>{await api("/relationships",json("POST",{left_id,right_id,left_column,right_column}));await reload();},"Relationship saved");
  }
  const label=(id:string)=>versions.find(item=>item.v.id===id)?.name||"Dataset";
  return <section className="card section-card"><div className="panel-head"><div><h2>Dataset relationships</h2><p>Review shared identifiers and document expected relationships. Analytics use the selected dataset version.</p></div><Link2 size={19}/></div>
    {error&&<p className="error-box">{error}</p>}
    {![...relations.suggestions,...relations.confirmed].length&&<p className="muted">No matching identifiers have been confirmed or suggested.</p>}
    {[...relations.suggestions,...relations.confirmed].map(r=><div className="list-row" key={r.id||`${r.left_id}-${r.right_id}-${r.left_column}`}>
      <span>{r.left_name||label(r.left_id)} · {r.left_column} ↔ {r.right_name||label(r.right_id)} · {r.right_column}</span>
      {r.id ? <>{editable&&<Button variant="ghost" disabled={busy} onClick={()=>void run(async()=>{await api(`/relationships/${r.id}`,json("DELETE"));await reload();},"Relationship removed")}>Remove</Button>}</>
       : editable&&<Button variant="outline" disabled={busy} onClick={()=>void confirm(r)}>Confirm</Button>}</div>)}
    {editable&&new Set(versions.map(item=>item.v.dataset_id)).size>1&&<form className="form-grid inline-edit" onSubmit={e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget));void confirm({left_id:left,right_id:right,left_column:String(data.left_column),right_column:String(data.right_column)});}}>
      {[["Left",left,setLeft],["Right",right,setRight]].map(([side,id,set])=><div className="stack" key={String(side)}><label>{String(side)} dataset<select required value={String(id)} onChange={e=>(set as (s:string)=>void)(e.target.value)}><option value="">Choose version</option>{versions.map(({v,name})=><option key={v.id} value={v.id}>{name} · {asDate(v.created_at)}</option>)}</select></label>
        <label>{String(side)} column<select key={String(id)} name={String(side).toLowerCase()+"_column"} required><option value="">Choose column</option>{versions.find(({v})=>v.id===id)?.v.schema.map(col=><option key={col.name}>{col.name}</option>)}</select></label></div>)}
      <Button type="submit" variant="outline" disabled={busy}>Save relationship</Button>
    </form>}
  </section>;
}

export function QualityPanel({version,onDatasets}:{version?:Version;onDatasets:()=>void}) {
  const quality=version?.quality;
  return <div className="split-grid"><QualityCard quality={quality}/><section className="card section-card">
    <div className="panel-head"><div><h2>Validation and cleaning</h2><p>Findings from the selected version</p></div><ShieldCheck size={20}/></div>
    {!quality?.rows?<Empty title="No quality results available" message="Select a dataset version that has finished processing."/>:<>
      <div className="summary-grid"><div><span>Rows received</span><strong>{format(quality.rows)}</strong></div><div><span>Rows processed</span><strong>{format(quality.processed)}</strong></div>
      <div><span>Invalid rows</span><strong>{format(quality.invalid)}</strong></div><div><span>Processing time</span><strong>{quality.processing_ms==null?"—":`${format(quality.processing_ms)} ms`}</strong></div></div>
      {(quality.issues||[]).length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Issue</th><th>Column</th><th>Count</th><th>Examples</th></tr></thead><tbody>{quality.issues?.map((issue,i)=><tr key={i}><td>{issue.type}{issue.removed?" (removed)":""}</td><td>{issue.column||"—"}</td><td>{issue.count??"—"}</td><td>{issue.rows?.join(", ")||issue.candidates?.join(", ")||"—"}</td></tr>)}</tbody></table></div>
        : <p className="muted">No validation issues were recorded for this version.</p>}
      <Button variant="outline" onClick={onDatasets}>Inspect dataset <ArrowUpRight size={16}/></Button>
    </>}
  </section></div>;
}

export function ReportsPanel({reports,version,datasets,filters,editable,busy,run,refresh}:{reports:Report[];version?:Version;datasets:Dataset[];filters:Filters;editable:boolean;busy:boolean;run:Run;refresh:()=>Promise<void>}) {
  const [type,setType]=useState("pdf");
  return <section className="card section-card"><div className="panel-head"><div><h2>Report library</h2><p>Download reports and generate new exports from the current dataset and filters.</p></div></div>
    {editable&&<form className="action-row" onSubmit={e=>{e.preventDefault();if(version)void run(async()=>{await api("/reports",json("POST",{...filters,version_id:version.id,format:type}));await refresh();},"Report queued");}}>
      <select aria-label="Report format" value={type} onChange={e=>setType(e.target.value)}><option value="pdf">PDF report</option><option value="xlsx">Excel workbook</option></select>
      <Button type="submit" disabled={busy||version?.status!=="ready"}><Plus size={17}/>Generate report</Button>
    </form>}
    {!reports.length?<Empty title="No reports generated" message={editable?"Choose a dataset and export format to create your first report.":"Generated reports available to your workspace appear here."}/>:
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Dataset</th><th>Format</th><th>Created</th><th>Status</th><th>Export</th></tr></thead>
      <tbody>{reports.map(r=><tr key={r.id}><td>{datasets.find(d=>d.versions.some(v=>v.id===r.version_id))?.name||"Dataset"}</td><td>{r.format.toUpperCase()}</td><td>{asDate(r.created_at)}</td><td><Status value={r.status}/></td>
        <td>{r.status==="ready"?<a className="link-button" href={fileHref(`/reports/${r.id}/download`)}><ArrowDownToLine size={16}/>Download</a>:"—"}</td></tr>)}</tbody></table></div>}
  </section>;
}

export function NotificationsPanel({notices,onRead}:{notices:Notice[];onRead:(id:string)=>void}) {
  return <section className="card section-card"><div className="panel-head"><div><h2>Workspace notifications</h2><p>Processing updates, data quality, reports and verification</p></div><Bell size={19}/></div>
    {!notices.length?<Empty title="You’re all caught up" message="New workspace updates will appear here."/>:<div className="notice-list">{notices.map(n=><article className="notice-row" key={n.id}>
      <span className={`dot ${n.read?"blue":n.level==="warning"?"amber":"green"}`}/><div><strong>{n.title}</strong><p>{n.message}</p><small>{asDate(n.created_at)}</small></div>
      {!n.read&&<Button variant="ghost" onClick={()=>onRead(n.id)}>Mark read</Button>}</article>)}</div>}
  </section>;
}

export function SettingsPanel({person,busy,run,refresh}:{person:Person;busy:boolean;run:Run;refresh:()=>Promise<void>}) {
  const [people,setPeople]=useState<Member[]>([]);
  const company=person.company;
  const manage=person.role==="owner"||person.role==="company_admin";
  const load=()=>api<Member[]>("/company/members").then(setPeople);
  const [error,setError]=useState("");
  const [inviteMessage,setInviteMessage]=useState("");
  useEffect(()=>{if(manage)void api<Member[]>("/company/members").then(setPeople).catch(e=>setError(e.message));},[manage]);
  if(!company)return null;
  return <div className="stack">
    <section className="card section-card"><div className="panel-head"><div><h2>{company.name}</h2><p>{company.industry} · {company.email}</p></div><Status value={company.status}/></div>
      <dl className="profile-grid">{Object.entries(company.profile).filter(([,value])=>value).map(([key,value])=><div key={key}><dt>{key.replaceAll("_"," ")}</dt><dd>{value}</dd></div>)}</dl>
      {manage&&<label className="checkbox-label"><input type="checkbox" disabled={busy} checked={company.llm_enabled} onChange={e=>void run(async()=>{await api("/company/settings",json("PATCH",{llm_enabled:e.target.checked}));await refresh();},"Preference updated")}/> Allow configured AI provider to rephrase computed answers and recommendations</label>}
      {manage&&<p className="muted">The configured provider receives questions and computed summaries for permitted datasets when this setting is enabled.</p>}
    </section>
    {manage&&<section className="card section-card"><div className="panel-head"><div><h2>Company members</h2><p>Invite representatives and manage workspace roles.</p></div></div>{error&&<p className="error-box">{error}</p>}
      {inviteMessage&&<p className="success-box" role="status">{inviteMessage}</p>}
      <form className="invite-form" onSubmit={e=>{e.preventDefault();const form=e.currentTarget;const data=Object.fromEntries(new FormData(form));
        setInviteMessage("");void run(async()=>{const result=await api<{message:string}>("/company/members",json("POST",data));setInviteMessage(result.message);form.reset();await load();});}}>
        <label>Name<input name="name" required/></label><label>Email<input name="email" type="email" required/></label>
        <label>Role<select name="role"><option value="analyst">Analyst</option><option value="viewer">Viewer</option>{person.role==="owner"&&<option value="company_admin">Company admin</option>}</select></label><Button type="submit" disabled={busy}>Send invite</Button>
      </form>
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead><tbody>
        {people.map(member=><tr key={member.id}><td>{member.name}</td><td>{member.email}</td><td>{member.role!=="owner"&&member.id!==person.id&&(person.role==="owner"||member.role!=="company_admin")?
          <select aria-label={`Role for ${member.name}`} value={member.role} disabled={busy} onChange={e=>{const role=e.target.value;void run(async()=>{await api(`/company/members/${member.id}`,json("PATCH",{role}));await load();},"Role updated");}}>
            <option value="analyst">Analyst</option><option value="viewer">Viewer</option>{person.role==="owner"&&<option value="company_admin">Company admin</option>}</select>:roleText(member.role)}</td><td>{member.verified?"Active":"Invited"}</td></tr>)}
      </tbody></table></div>
    </section>}
  </div>;
}

type Operations={jobs:Record<string,number>;reports:Record<string,number>;usage:Record<string,number>;audit:{id:string;action:string;company_id:string|null;actor_id:string|null;created_at:string}[]};
type Document={id:string;name:string;created_at:string};
export function AdminPanel({onLogout,busy,run}:{onLogout:()=>void;busy:boolean;run:Run}) {
  const [companies,setCompanies]=useState<Company[]>([]);
  const [users,setUsers]=useState<Member[]>([]);
  const [ops,setOps]=useState<Operations|null>(null);
  const [selected,setSelected]=useState("");
  const [documents,setDocuments]=useState<Document[]>([]);
  const [health,setHealth]=useState("Checking");
  const [error,setError]=useState("");
  const [tab,setTab]=useState("Companies");
  const [nextStatus,setNextStatus]=useState("approved");
  async function load() {
    const [company,member,operations]=await Promise.all([api<Company[]>("/admin/companies"),api<Member[]>("/admin/users"),api<Operations>("/admin/operations")]);
    setCompanies(company);setUsers(member);setOps(operations);
  }
  useEffect(()=>{void load().catch(e=>setError(e.message));void fetch(healthHref).then(r=>setHealth(r.ok?"Operational":"Unavailable")).catch(()=>setHealth("Unavailable"));},[]);
  useEffect(()=>{setDocuments([]);if(selected)void api<Document[]>(`/admin/companies/${selected}/documents`).then(setDocuments).catch(e=>setError(e.message));},[selected]);
  const company=companies.find(c=>c.id===selected);
  return <main className="admin-screen"><div className="admin-top"><Brand/><Button variant="outline" onClick={onLogout}>Sign out</Button></div>
    <header className="page-head"><div><h1>Platform administration</h1><p>Review companies, manage roles and monitor processing.</p></div><Status value={health}/></header>
    {error&&<div className="error-box" role="alert">{error}</div>}
    <div className="tabs">{["Companies","Users","Operations"].map(item=><button key={item} className={tab===item?"active":""} onClick={()=>setTab(item)}>{item}</button>)}</div>
    {tab==="Companies"&&<div className="stack"><section className="card section-card"><h2>Company verification</h2>{companies.length?<div className="table-scroll"><table className="data-table"><thead><tr><th>Company</th><th>Industry</th><th>Email</th><th>Status</th><th>Action</th></tr></thead><tbody>
      {companies.map(c=><tr key={c.id}><td><strong>{c.name}</strong></td><td>{c.industry}</td><td>{c.email} · {c.verified?"Confirmed":"Unconfirmed"}</td><td><Status value={c.status}/></td><td><Button variant="outline" onClick={()=>{setSelected(c.id);setNextStatus(c.verified?"approved":"needs_info");}}>Review</Button></td></tr>)}</tbody></table></div>:<Empty title="No company registrations"/>}</section>
      {company&&<section className="card section-card"><div className="panel-head"><div><h2>{company.name}</h2><p>{company.note||"Review company details and supporting documents."}</p></div><button className="icon-button" aria-label="Close company review" onClick={()=>setSelected("")}><X size={19}/></button></div>
        <dl className="profile-grid">{Object.entries(company.profile).filter(([,v])=>v).map(([key,value])=><div key={key}><dt>{key.replaceAll("_"," ")}</dt><dd>{value}</dd></div>)}</dl>
        <h3>Verification documents</h3>{documents.map(d=><a key={d.id} className="link-button" href={fileHref(`/admin/documents/${d.id}`)}><ArrowDownToLine size={16}/>{d.name} · {asDate(d.created_at)}</a>)}
        <form className="stack" onSubmit={e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget));void run(async()=>{await api(`/admin/companies/${company.id}/review`,json("POST",data));await load();},"Review saved");}}>
          <label>Decision<select name="status" value={nextStatus} onChange={e=>setNextStatus(e.target.value)}><option value="approved" disabled={!company.verified}>Approve or reactivate</option><option value="needs_info">Request more information</option><option value="rejected">Reject</option><option value="suspended">Suspend</option></select></label>
          <label>Review note<textarea name="note" required={nextStatus!=="approved"} maxLength={1500}/></label><Button type="submit" disabled={busy}>Save decision</Button>
        </form>
      </section>}</div>}
    {tab==="Users"&&<section className="card section-card"><h2>Platform users</h2><div className="table-scroll"><table className="data-table"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Platform access</th></tr></thead><tbody>
      {users.map(u=><tr key={u.id}><td>{u.name}</td><td>{u.email}</td><td>{roleText(u.role||"Inactive")}</td><td>{u.eligible?<Button variant="outline" disabled={busy} onClick={()=>void run(async()=>{await api(`/admin/users/${u.id}`,json("PATCH",{enabled:!u.platform_admin}));await load();},"Platform role updated")}>{u.platform_admin?"Revoke admin":"Grant admin"}</Button>:"Company member"}</td></tr>)}
    </tbody></table></div></section>}
    {tab==="Operations"&&<div className="stack"><section className="card section-card"><h2>Usage and processing</h2><div className="summary-grid">{Object.entries(ops?.usage||{}).map(([k,v])=><div key={k}><span>{k}</span><strong>{v}</strong></div>)}
      {Object.entries(ops?.jobs||{}).map(([k,v])=><div key={k}><span>{k} dataset jobs</span><strong>{v}</strong></div>)}{Object.entries(ops?.reports||{}).map(([k,v])=><div key={k}><span>{k} report jobs</span><strong>{v}</strong></div>)}</div></section>
      <section className="card section-card"><h2>Audit events</h2><div className="table-scroll"><table className="data-table"><thead><tr><th>Action</th><th>Company</th><th>Actor</th><th>Recorded</th></tr></thead><tbody>
        {ops?.audit.map(event=><tr key={event.id}><td>{event.action}</td><td>{companies.find(c=>c.id===event.company_id)?.name||"Platform"}</td><td>{users.find(u=>u.id===event.actor_id)?.email||"System"}</td><td>{asDate(event.created_at)}</td></tr>)}
      </tbody></table></div></section></div>}
  </main>;
}
