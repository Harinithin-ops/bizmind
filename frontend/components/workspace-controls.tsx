"use client";

import { useState, type FormEvent } from "react";
import { CalendarDays, ChevronDown, Database, SlidersHorizontal, X } from "lucide-react";
import { asDate, blankFilters, type Analytics, type Dataset, type Filters, type Version } from "@/lib/api";
import { Status } from "./operations";
import { Button } from "./ui/button";

const filterLabels = {start:"From",end:"To",category:"Category",segment:"Segment"} as const;

export function DatasetScope({datasets,dataset,version,filters,canFilter,onSelect,onFilter,onChangeFilters}: {
  datasets: Dataset[]; dataset: Dataset; version: Version; filters: Filters; canFilter: boolean;
  onSelect: (id:string)=>void; onFilter: ()=>void; onChangeFilters: (filters:Filters)=>void;
}) {
  const active = Object.entries(filters).filter((entry): entry is [keyof Filters,string] => Boolean(entry[1]));
  const canMapFilters = ["date","category","segment"].some(key=>version.mappings[key]);
  const pickDataset = (id:string) => {
    const selected = datasets.find(item=>item.id===id);
    const target = selected?.versions.find(item=>item.status==="ready") || selected?.versions[0];
    if (target) onSelect(target.id);
  };
  return <section className="card dataset-scope" aria-label="Analysis scope">
    <div className="scope-fields">
      <label className="scope-label"><span><Database size={14}/> Dataset</span>
        <select value={dataset.id} onChange={event=>pickDataset(event.target.value)}>
          {datasets.filter(item=>item.versions.length).map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
        </select><ChevronDown className="scope-chevron" size={14}/>
      </label>
      <label className="scope-label"><span>Version</span>
        <select value={version.id} onChange={event=>onSelect(event.target.value)} disabled={dataset.versions.length<2}>
          {dataset.versions.map((item,index)=><option key={item.id} value={item.id}>
            {dataset.versions.length===1?"Only version":`v${dataset.versions.length-index} · ${asDate(item.created_at)}${index===0?" · Latest":""}`}
          </option>)}
        </select><ChevronDown className="scope-chevron" size={14}/>
      </label>
      <div className="scope-status"><Status value={version.status}/></div>
      {canFilter&&version.status==="ready"&&canMapFilters&&<Button className="scope-filter" variant="outline" onClick={onFilter}>
        <SlidersHorizontal size={16}/> Filters{active.length>0?` (${active.length})`:""}
      </Button>}
    </div>
    {canFilter&&active.length>0&&<div className="scope-chips" aria-label="Active filters">
      {active.map(([key,value])=><button type="button" key={key} className="filter-chip" aria-label={`Remove ${filterLabels[key]} filter`}
        onClick={()=>onChangeFilters({...filters,[key]:null})}>{filterLabels[key]} <strong>{value}</strong><X size={13}/></button>)}
      <button type="button" className="link-button" onClick={()=>onChangeFilters(blankFilters)}>Clear all</button>
    </div>}
  </section>;
}

export function AnalysisFilters({version,filters,result,onApply}: {version:Version;filters:Filters;result:Analytics|null;onApply:(filters:Filters)=>void}) {
  const [error,setError]=useState("");
  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const read = (key:keyof Filters) => String(values.get(key) || "").trim() || null;
    const next = {start:read("start"),end:read("end"),category:read("category"),segment:read("segment")};
    if (next.start&&next.end&&next.start>next.end) {
      setError("The end date must fall on or after the start date.");
      return;
    }
    onApply(next);
  }
  return <form className="stack" onSubmit={submit} onChange={()=>setError("")}>
    {version.mappings.date&&<fieldset className="filter-dates"><legend><CalendarDays size={16}/> Reporting period</legend>
      <div className="form-grid">
        <label>From<input name="start" type="date" defaultValue={filters.start||""} min="1700-01-01" max="2200-12-31"/></label>
        <label>To<input name="end" type="date" defaultValue={filters.end||""} min="1700-01-01" max="2200-12-31"/></label>
      </div>
    </fieldset>}
    {(["category","segment"] as const).map(key=>version.mappings[key]&&<label key={key}>{filterLabels[key]}
      <input name={key} defaultValue={filters[key]||""} list={`filter-${key}`} maxLength={200}/>
      <datalist id={`filter-${key}`}>{result?.groups[key]?.map(row=><option key={row.label} value={row.label}/>)}</datalist>
    </label>)}
    {error&&<p className="error-box" role="alert">{error}</p>}
    <div className="action-row"><Button type="submit">Apply filters</Button><Button variant="outline" onClick={()=>onApply(blankFilters)}>Reset filters</Button></div>
  </form>;
}
