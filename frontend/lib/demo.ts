import type { Analytics, Dataset, Filters, Notice, Point, Quality, Recommendation, Version } from "./api";
import { format, monthName } from "./api";

const demoCurrency = "INR";

const directory = [
  {id: "sales", name: "Monthly sales", file: "monthly-sales.csv", category: "Finance", rows: 12, missing: 1},
  {id: "expenses", name: "Operating expenses", file: "operating-expenses.xlsx", category: "Finance", rows: 12, missing: 1},
  {id: "inventory", name: "Inventory snapshot", file: "inventory-snapshot.xlsx", category: "Operations", rows: 6, missing: 0},
];
const months = ["2025-01","2025-02","2025-03","2025-04","2025-05","2025-06","2025-07","2025-08","2025-09","2025-10","2025-11","2025-12"];
const sales = [72400,78700,75100,94600,88700,104100,99200,112800,108500,126100,118000,132600];
const expense = [43100,46500,44700,52600,51000,56200,54400,58800,61200,65700,62900,73400];
export const demoTrends = months.map((period,i) => ({period,revenue:sales[i],expense:expense[i],profit:sales[i]-expense[i]}));
export function downloadDemoSales() {
  const rows = demoTrends.map(({period,revenue,expense}, index) =>
    [period + "-01",revenue,expense,demoCurrency,index === demoTrends.length - 1 ? "" : "Reconciled"].join(","));
  const url = URL.createObjectURL(new Blob(["Date,Revenue,Expenses,Currency,Notes\r\n",rows.join("\r\n"),"\r\n"], {type:"text/csv"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "studio-north-monthly-sales.csv";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const quality = (rows: number, missing: number): Quality => ({rows, processed: rows, valid: rows - missing,
  score: Math.round(1000 * (rows - missing) / rows) / 10, missing, invalid: 0, duplicates: 0,
  issues: missing ? [{type: "Missing cells retained", count: missing, column: "Notes"}] : []});
const column = (name: string, type: string, distinct: number, missing = 0) => ({name,type,distinct,missing,invalid:0});

const makeVersion = (entry: typeof directory[number], i: number): Version => {
  const types = entry.id === "inventory"
    ? [column("SKU","identifier",6),column("Available Stock","numeric",6),column("Product Category","category",6)]
    : [column("Date","date",12),...(entry.id === "sales" ? [column("Revenue","currency",12)] : []),column("Expenses","currency",12),column("Notes","text",2,1)];
  return {id: entry.id,dataset_id:entry.id,filename:entry.file,created_at:`2025-12-${20-i*4}T12:00:00Z`,status:"ready",
    schema:types,mappings:entry.id === "inventory" ? {product:"SKU",stock:"Available Stock",category:"Product Category"} :
      {...(entry.id === "sales" ? {revenue:"Revenue"} : {}),date:"Date",expense:"Expenses"},
    options:{},quality:quality(entry.rows,entry.missing),error:""};
};
export const demoCategories = [{id:"Finance", name:"Finance"},{id:"Operations",name:"Operations"}];
export const demoDatasets: Dataset[] = directory.map((entry,i) => {
  const version = makeVersion(entry,i);
  return {id:entry.id,name:entry.name,category_id:entry.category,
    description:entry.id === "sales" ? "Monthly revenue and expenses for the sample workspace." : "Sample dataset.",
    created_at:version.created_at,versions:[version]};
});

const recommendation = (latest: Point, previous: Point): Recommendation => ({
  title: `Review the expense increase in ${monthName(latest.period)}`,
  problem: "Monthly costs rose in the last completed period.",
  evidence: `Reported expenses moved from ${format(Number(previous.expense),demoCurrency)} in ${previous.period} to ${format(Number(latest.expense),demoCurrency)} in ${latest.period}.`,
  explanation: "Higher spending may reflect greater demand, changing supplier rates, or accounting timing.",
  action: "Review supplier and operating costs before setting next month’s budget.",
  benefit: "Understand what drove spending and where to investigate further.",
  confidence: "Moderate",
  limitations: "Monthly totals cannot establish the cause of the change or estimate savings.",
});

export function demoAnalytics(version: string, filters: Filters): Analytics {
  const inventory = [{label:"Accessories",stock:118,records:2},{label:"Components",stock:94,records:2},{label:"Packaging",stock:252,records:2}]
    .filter(row=>!filters.category||row.label===filters.category);
  const trends: Point[] = version === "inventory" ? [] : demoTrends
    .filter(row => (!filters.start || row.period + "-01" >= filters.start) && (!filters.end || row.period + "-01" <= filters.end))
    .map(row => version === "expenses" ? {period:row.period,expense:row.expense} : row);
  const total = (role: string) => trends.length && trends.some(row => Number.isFinite(row[role]))
    ? trends.reduce((sum,row) => sum + Number(row[role] || 0),0) : null;
  const allRevenue = total("revenue");
  const allProfit = total("profit");
  const last = trends.at(-1);
  const prior = trends.at(-2);
  const shift = last && prior && prior.revenue ? (Number(last.revenue) / Number(prior.revenue) - 1) * 100 : null;
  const metric = (label: string, value: number | null) => ({label, value, reason: value == null ? "Not available – Required data columns are missing." : ""});
  const canPredict = Boolean(last && trends.length >= 9);
  const monthIndex = last ? months.indexOf(last.period) : 11;
  const forecasts: Analytics["forecasts"] = {};
  for (const role of ["revenue","expense","profit"]) {
    if (total(role) == null) continue;
    if (!canPredict) {
      forecasts[role] = {status:"insufficient",reason:"A forecast needs at least nine consecutive observed months."};
      continue;
    }
    const fit = (rows: Point[]) => {
      const meanX = (rows.length - 1) / 2;
      const meanY = rows.reduce((sum,row) => sum + Number(row[role]),0) / rows.length;
      const slope = rows.reduce((sum,row,i) => sum + (i-meanX)*(Number(row[role])-meanY),0) /
        rows.reduce((sum,_,i) => sum + (i-meanX)**2,0);
      return (x: number) => meanY + slope * (x-meanX);
    };
    const train = trends.slice(0,-3);
    const predictHoldout = fit(train);
    const errors = trends.slice(-3).map((row,i) => predictHoldout(train.length + i) - Number(row[role]));
    const mae = errors.reduce((sum,error) => sum + Math.abs(error),0) / errors.length;
    const rmse = Math.sqrt(errors.reduce((sum,error) => sum + error ** 2,0) / errors.length);
    const predict = fit(trends);
    forecasts[role] = {status:"ready",model:"Linear trend",mae,rmse,validation_months:3,reason:"Projection bands use held-out errors from the sample series.",
      points:[1,2,3].map((step) => {
        const period = new Date(Date.UTC(2025,monthIndex+step,1)).toISOString().slice(0,7);
        const value = predict(trends.length + step - 1);
        return {period,value,lower:value - 1.96*rmse,upper:value + 1.96*rmse};
      })};
  }
  return {
    metrics:{revenue:metric("Total revenue",allRevenue),expense:metric("Total expenses",total("expense")),
      profit:metric("Net profit",allProfit),margin:metric("Profit margin",allRevenue && allProfit != null ? 100*allProfit/allRevenue : null),
      growth:metric("Revenue growth",shift), ...(version === "inventory" ? {stock:metric("Reported stock",inventory.length?inventory.reduce((sum,row)=>sum+row.stock,0):null)} : {})},
    trends, groups:version === "inventory" ? {category:inventory} : {},
    forecasts, anomalies:[], recommendations:last && prior && Number(last.expense) > Number(prior.expense) ? [recommendation(last,prior)] : [],
    churn:{status:"insufficient",reason:"This sample has no labeled customer history."},
    currency:version === "inventory" ? null : demoCurrency, rows:version === "inventory" ? inventory.reduce((sum,row)=>sum+row.records,0) : trends.length,
    limitations:["Sample data is illustrative.","Financial amounts use Indian rupees (INR). Forecasts are estimates based on sample history."],
  };
}

export const demoNotices: Notice[] = [
  {id:"n1", title:"Monthly sales is ready", message:"Sales records are processed and ready to explore.", level:"info", created_at:"2025-12-20T12:00:00Z", read:false},
  {id:"n2", title:"Review data quality", message:"Operating expenses contains a missing note.", level:"warning", created_at:"2025-12-16T12:00:00Z", read:false},
  {id:"n3", title:"Inventory snapshot is ready", message:"The latest six stock positions are ready to explore.", level:"info", created_at:"2025-12-12T12:00:00Z", read:true},
];
