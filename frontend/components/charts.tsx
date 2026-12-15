"use client";

import { useId, useState } from "react";
import { Activity, ArrowUpRight, ChartNoAxesCombined, Coins, Database, TrendingUp, Wallet } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Analytics, Dataset, format, Group, monthName, Point, Quality } from "@/lib/api";

const GREEN = "#24a17c";
const BLUE = "#8b9bc9";
const GOLD = "#e6a446";
const CURRENCY_SERIES = ["revenue","expense","profit","spend"];
const SERIES: Record<string,{title:string;color:string}> = {
  revenue:{title:"Revenue",color:GREEN},expense:{title:"Expenses",color:BLUE},profit:{title:"Profit",color:GOLD},
  units:{title:"Units",color:GREEN},stock:{title:"Stock",color:BLUE},customers:{title:"Customers",color:GREEN},
  attendance:{title:"Attendance",color:GREEN},movement:{title:"Stock movement",color:GREEN},spend:{title:"Marketing spend",color:GOLD},
};

export function Empty({ title, message, children }: {title:string;message?:string;children?:React.ReactNode}) {
  return <div className="empty"><div className="empty-icon"><Database size={21}/></div><h3>{title}</h3>{message && <p>{message}</p>}{children}</div>;
}

export function Metrics({result, datasets}: {result:Analytics | null;datasets:Dataset[]}) {
  const extra = result?.metrics ? Object.keys(result.metrics).filter(key => !["revenue","profit","expense","margin"].includes(key) && result.metrics[key].value != null) : [];
  const primary = ["revenue","expense","profit","margin"].filter(key => result?.metrics[key]?.value != null);
  const keys = [...primary,...extra].slice(0,4);
  const icons = [Coins,Wallet,ChartNoAxesCombined,Activity];
  const note = ["Income across selected records","Spending across selected records","Profit across selected records","Net profit as a share of revenue"];
  const currencyKeys = ["revenue","expense","profit","salary","gross_profit","sales","spend","average_order","cac"];
  const ready = datasets.flatMap(dataset=>dataset.versions.find(version=>version.status==="ready") || []);
  const fallback = [{label:"Datasets",value:datasets.length},{label:"Records processed",value:ready.reduce((sum,version)=>sum+(version.quality.processed||0),0)},
    {label:"Ready datasets",value:ready.length},{label:"Queued versions",value:datasets.flatMap(d=>d.versions).filter(v=>v.status==="queued").length}];
  const items = keys.length ? keys.map((key,i)=>({key,label:result?.metrics[key]?.label ?? key,value:result?.metrics[key]?.value, note: ["revenue","expense","profit","margin"].includes(key) ? note[["revenue","expense","profit","margin"].indexOf(key)] : "Computed from selected records", icon:icons[i]}))
    : fallback.map((item,i)=>({...item,key:item.label,note:"Workspace totals",icon:icons[i]}));
  return <div className="metric-grid">{items.map(({key,label,value,note:subtitle,icon:Icon},i) => {
    const change = key === "revenue" ? result?.metrics.growth?.value : null;
    const percentage = ["margin","growth","expense_ratio","retention","conversion_rate","customer_growth"].includes(key);
    return <article className="card metric" key={key}><div className="metric-head"><span className={`metric-icon color-${i}`}><Icon size={18} strokeWidth={1.8}/></span>
      {change != null && <span className={`change ${change < 0 ? "down" : ""}`}><ArrowUpRight size={13}/>{change > 0 ? "+" : ""}{format(change)}%</span>}</div>
      <div className="metric-label">{label}</div><div className="metric-value">{format(value,currencyKeys.includes(key)? result?.currency : null,true)}{value != null && percentage ? "%" : ""}</div>
      <div className="metric-caption">{value == null ? (result?.metrics[key]?.reason || "Required columns are missing.") : change != null ? "vs. previous month" : subtitle}</div>
    </article>;
  })}</div>;
}

export function TrendChart({points,currency,keys,onPeriod}: {points:Point[];currency?:string | null;keys?:string[];onPeriod?:(month:string)=>void}) {
  const id = useId();
  const [mode,setMode] = useState<"area"|"line">("area");
  const [hidden,setHidden] = useState<string[]>([]);
  const available = (keys || Object.keys(SERIES)).filter(key=>points.some(point=>point[key] != null)).slice(0,3);
  const enabled = available.filter(key=>!hidden.includes(key));
  const visible = enabled.length ? enabled : available.slice(0,1);
  const Chart = mode === "area" ? AreaChart : LineChart;
  const monetary = visible.every(key=>CURRENCY_SERIES.includes(key));
  const amount = (value: number, short = false) => format(value,monetary ? currency : null,short);
  return <article className="card chart-card">
    <div className="panel-head"><div><h2>{keys?.length === 1 ? `${SERIES[keys[0]]?.title || keys[0]} trend` : "Performance trends"}</h2><p>Monthly breakdown across selected records</p></div>
      <div className="toggle" aria-label="Chart type"><button type="button" className={mode==="area"?"active":""} aria-pressed={mode==="area"} onClick={()=>setMode("area")}>Area</button>
        <button type="button" className={mode==="line"?"active":""} aria-pressed={mode==="line"} onClick={()=>setMode("line")}>Line</button></div></div>
    {!available.length ? <Empty title="No monthly trend available" message="A mapped date and numeric measure are needed to plot performance."/> : <>
      <div className="legend">{available.map(key=><button key={key} type="button" aria-pressed={visible.includes(key)} onClick={()=>setHidden(items=>visible.includes(key)?visible.length>1?[...items,key]:items:items.filter(item=>item!==key))}><i style={{background:SERIES[key]?.color || GREEN}}/>{SERIES[key]?.title || key}</button>)}</div>
      <div className="chart-area"><ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <Chart data={points} margin={{top:14,right:10,left:0,bottom:3}} onClick={event=>{ if(onPeriod && event?.activeLabel) onPeriod(String(event.activeLabel)); }}>
          <defs>{available.map(key=><linearGradient key={key} id={id+key} x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor={SERIES[key]?.color || GREEN} stopOpacity={0.22}/><stop offset="100%" stopColor={SERIES[key]?.color || GREEN} stopOpacity={0.02}/></linearGradient>)}</defs>
          <CartesianGrid stroke="#e5ede9" vertical={false} strokeDasharray="3 4"/><XAxis dataKey="period" tickFormatter={monthName} axisLine={false} tickLine={false} tickMargin={11} minTickGap={13} tick={{fill:"#697e75",fontSize:11}}/>
          <YAxis width={59} tickFormatter={(value:number)=>amount(value,true)} axisLine={false} tickLine={false} tick={{fill:"#697e75",fontSize:11}}/>
          <Tooltip labelFormatter={(value)=>String(value)} formatter={(value,name)=>[format(Number(value),CURRENCY_SERIES.includes(String(name))?currency:null),SERIES[String(name)]?.title || String(name)]}/>
          {visible.map(key=>mode === "area" ? <Area key={key} dataKey={key} type="monotone" stroke={SERIES[key]?.color || GREEN} strokeWidth={2.5} fill={`url(#${id+key})`} isAnimationActive={false}/>
            : <Line key={key} dataKey={key} type="monotone" stroke={SERIES[key]?.color || GREEN} strokeWidth={2.5} dot={false} isAnimationActive={false}/>)}
        </Chart>
      </ResponsiveContainer></div>
      <details className="chart-values">
        <summary>View monthly values</summary>
        <div className="table-scroll"><table className="data-table"><thead><tr><th scope="col">Month</th>{visible.map(key=><th scope="col" key={key}>{SERIES[key]?.title||key}</th>)}</tr></thead>
          <tbody>{points.map(point=><tr key={point.period}><th scope="row">{point.period}</th>{visible.map(key=>{
            const value=point[key];return <td key={key}>{format(typeof value==="number"?value:null,CURRENCY_SERIES.includes(key)?currency:null)}</td>;
          })}</tr>)}</tbody>
        </table></div>
      </details>
    </>}
  </article>;
}

export function QualityCard({quality,onOpen}: {quality?:Quality;onOpen?:()=>void}) {
  const score = quality?.score;
  const data = [{name:"Quality",value:score ?? 0},{name:"Remaining",value:Math.max(0,100-(score ?? 0))}];
  return <article className="card quality-card">
    <div className="panel-head"><div><h2>Data health</h2><p>Selected dataset quality</p></div><span className="subtle-icon"><Activity size={17}/></span></div>
    <div className="quality-chart"><ResponsiveContainer width="100%" height="100%" minWidth={0}><PieChart><Pie data={data} dataKey="value" cx="50%" cy="50%" innerRadius={60} outerRadius={72} startAngle={90} endAngle={-270} stroke="none" cornerRadius={5} isAnimationActive={false}><Cell fill="#29a780"/><Cell fill="#e8f2ed"/></Pie></PieChart></ResponsiveContainer>
      <div className="quality-center"><strong>{score == null?"—":`${format(score)}%`}</strong><span>Quality score</span></div></div>
    <dl className="quality-summary"><div><dt><i className="dot green"/>Valid records</dt><dd>{format(quality?.valid)}</dd></div>
      <div><dt><i className="dot amber"/>Missing cells</dt><dd>{format(quality?.missing)}</dd></div>
      <div><dt><i className="dot blue"/>Duplicate rows</dt><dd>{format(quality?.duplicates)}</dd></div></dl>
    {onOpen && <button className="link-button quality-link" onClick={onOpen}>View quality report <ArrowUpRight size={15}/></button>}
  </article>;
}

export function GroupChart({rows,metric,currency}: {rows:Group[];metric:string;currency?:string|null}) {
  const data = rows.filter(row=>row[metric] != null).sort((a,b)=>Number(b[metric])-Number(a[metric])).slice(0,10);
  if (!data.length) return <Empty title="No breakdown available" message="Choose a measure and a dimension with reported values." />;
  return <div className="chart-area"><ResponsiveContainer width="100%" height="100%" minWidth={0}><BarChart data={data} margin={{left:6,right:10,top:14,bottom:8}}><CartesianGrid vertical={false} stroke="#e5ede9" strokeDasharray="3 4"/>
    <XAxis dataKey="label" tick={{fontSize:11}} tickLine={false} axisLine={false}/><YAxis width={60} tickFormatter={(value:number)=>format(value,currency,true)} tick={{fontSize:11}} tickLine={false} axisLine={false}/>
    <Tooltip formatter={(value)=>[format(Number(value),currency),metric]}/><Bar dataKey={metric} fill={GREEN} radius={[5,5,0,0]} isAnimationActive={false}/></BarChart></ResponsiveContainer></div>;
}

export function ForecastChart({result,metric}: {result:Analytics;metric:string}) {
  const forecast = result.forecasts[metric];
  if (!forecast || !forecast.points) return <Empty title="Forecast unavailable" message={forecast?.reason || "There is no mapped time series for this measure."}/>;
  const historical = metric === "sales" ? "revenue" : metric;
  const actual = result.trends.filter(row=>row[historical] != null).slice(-12);
  const last = actual.at(-1);
  const chart = [...actual.map(row=>({period:row.period,actual:row[historical],estimate:row===last?row[historical]:null})),
    ...forecast.points.map(row=>({period:row.period,actual:null,estimate:row.value,band:[row.lower,row.upper]}))];
  const currency = ["revenue","profit","expense","sales"].includes(metric) ? result.currency : null;
  return <>
    <div className="chart-area chart-tall"><ResponsiveContainer width="100%" height="100%" minWidth={0}><AreaChart data={chart} margin={{top:15,right:12,left:8,bottom:5}}>
      <CartesianGrid stroke="#e5ede9" vertical={false} strokeDasharray="3 4"/>
      <XAxis dataKey="period" tickFormatter={monthName} axisLine={false} tickLine={false} tick={{fontSize:11}}/>
      <YAxis width={72} tickFormatter={(value:number)=>format(value,currency,true)} axisLine={false} tickLine={false} tick={{fontSize:11}}/>
      <Tooltip formatter={(value,name)=>[Array.isArray(value)?value.map(v=>format(Number(v),currency)).join(" – "):format(Number(value),currency),String(name)]}/>
      <Area name="Uncertainty band" dataKey="band" stroke="none" fill="#bde3d4" fillOpacity={0.52} isAnimationActive={false}/>
      <Area name="Actual" dataKey="actual" stroke={GREEN} fill="none" strokeWidth={2} isAnimationActive={false}/>
      <Area name="Estimate" dataKey="estimate" stroke={BLUE} strokeDasharray="6 4" fill="none" strokeWidth={2.5} isAnimationActive={false}/>
    </AreaChart></ResponsiveContainer></div>
    <div className="forecast-meta"><span><TrendingUp size={16}/>{forecast.model}</span><span>MAE {format(forecast.mae,currency)}</span><span>RMSE {format(forecast.rmse,currency)}</span>{forecast.mape != null && <span>MAPE {format(forecast.mape)}%</span>}<span>{forecast.validation_months} validation months</span></div>
    <p className="muted">{forecast.reason}</p>
  </>;
}
