"use client";

import { ArrowLeft, ArrowRight, Building2, LockKeyhole, UploadCloud } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, json, workspaceApiAvailable } from "@/lib/api";
import { Button } from "./ui/button";

export type AccessMode = "login"|"register"|"forgot"|"resend"|"verify"|"reset"|"invite"|"document";
const labels: Record<AccessMode,[string,string,string]> = {
  login:["Sign in to BizMind","Access your company’s business intelligence workspace.","Sign in"],
  register:["Create a company workspace","We’ll confirm your official email before a platform administrator reviews your documents.","Submit registration"],
  forgot:["Reset your password","Enter your account email to request a secure reset link.","Send reset link"],
  resend:["Confirm your email","Enter your company email to request a new verification link.","Send verification link"],
  verify:["Confirm your company email","Confirm your email to continue to platform review.","Confirm email"],
  reset:["Choose a new password","Use at least 12 characters.","Save password"],
  invite:["Set up your account","Choose a password to join your company’s workspace.","Accept invitation"],
  document:["Update your verification document","Sign in with your company credentials and submit the requested document.","Submit document"],
};
const companyFields = [
  ["name","Company name","text"],["email","Official company email","email"],
  ["website","Company website","url"],
  ["location","Company location","text"],["address","Company address","text"],
  ["registration_number","Registration number (if applicable)","text"],["employees","Number of employees","number"],
  ["representative","Representative name","text"],["designation","Representative designation","text"],["contact","Contact number","tel"],
];
const businessDomains = [
  "Hospital / healthcare", "E-commerce", "IT company / software", "Hotels / hospitality",
  "Retail / wholesale", "Manufacturing", "Banking / financial services", "Education",
  "Logistics / transportation", "Agriculture", "Construction / real estate",
  "Food / restaurants", "Consulting / professional services", "Media / entertainment", "Nonprofit",
];

export function Brand() {
  return <div className="brand"><img src="/mark.svg" width="37" height="37" alt=""/><div>BizMind<span> AI</span></div></div>;
}

export function Access({mode,token,onMode,onClose,onLogin}:{mode:AccessMode;token:string;onMode:(mode:AccessMode)=>void;onClose:()=>void;onLogin:()=>Promise<void>}) {
  const [error,setError] = useState("");
  const [info,setInfo] = useState("");
  const [busy,setBusy] = useState(false);
  const [file,setFile] = useState("");
  const [businessDomain,setBusinessDomain] = useState("");
  const [heading,description,submit] = labels[mode];
  const change = (next:AccessMode) => {setError("");setInfo("");setFile("");onMode(next);};

  async function handle(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");setInfo("");setBusy(true);
    const form = new FormData(event.currentTarget);
    const inputs = Object.fromEntries(form.entries());
    try {
      if (mode === "register" || mode === "document") {
        const payload = {...inputs};
        delete payload.file;
        if (mode === "register") {
          if (payload.industry === "other") payload.industry = String(payload.other_industry ?? "").trim();
          delete payload.other_industry;
        }
        const body = new FormData();
        body.set("payload",JSON.stringify(payload));
        body.set("file",inputs.file);
        const result = await api<{message:string}>(mode === "register" ? "/auth/register" : "/auth/verification-document",{method:"POST",body});
        setInfo(result.message);
      } else {
        const values = ["verify","reset","invite"].includes(mode) ? {...inputs,token} : inputs;
        const result = await api<{message?:string}>(`/auth/${mode}`,json("POST",values));
        if(mode==="login"){ await onLogin(); return; }
        setInfo(result.message || "Request completed.");
      }
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Something went wrong.");
    } finally {setBusy(false);}
  }

  return <main className="access-screen">
    <div className="access-top"><Brand/><Button variant="outline" onClick={onClose}><ArrowLeft size={16}/> Sample workspace</Button></div>
    <section className={`card auth-card ${mode==="register"?"auth-wide":""}`}>
      <span className="auth-emblem">{mode==="register"?<Building2 size={23}/>:<LockKeyhole size={23}/>}</span>
      <h1>{heading}</h1><p className="muted">{description}</p>
      {!workspaceApiAvailable&&<p className="loading-line" role="status">This deployment runs the sample workspace. Company accounts and uploads become available when the workspace API is connected.</p>}
      {error && <div className="error-box" role="alert">{error}</div>}
      {info && <div className="success-box" role="status">{info}</div>}
      {!info && workspaceApiAvailable && <form onSubmit={handle} className="access-form">
        {mode==="register" ? <div className="form-grid">{companyFields.map(([key,label,type])=><label key={key}>{label}
          <input name={key} type={type} min={type==="number"?1:undefined} required={key!=="registration_number"}/></label>)}
          <label>Business domain<select name="industry" required value={businessDomain} onChange={event=>setBusinessDomain(event.target.value)}>
            <option value="" disabled>Select your business domain</option>
            {businessDomains.map(domain=><option key={domain} value={domain}>{domain}</option>)}
            <option value="other">Other</option>
          </select></label>
          {businessDomain==="other"&&<label>Specify your business domain<input name="other_industry" required minLength={2} maxLength={100}/></label>}
        </div>
          : ["login","forgot","resend","document"].includes(mode) && <label>Company email<input autoComplete="email" type="email" name={mode==="document"?"company_email":"email"} required/></label>}
        {["login","register","reset","invite","document"].includes(mode) && <label>Password<input autoComplete={mode==="login"||mode==="document"?"current-password":"new-password"} name="password" type="password" required minLength={["login","document"].includes(mode)?1:12} maxLength={128}/></label>}
        {["register","document"].includes(mode) && <label className="file-field"><UploadCloud size={20}/><span>{file || "Choose verification document (PDF, PNG or JPG)"}</span>
          <input name="file" type="file" accept=".pdf,.png,.jpg,.jpeg" required onChange={e=>setFile(e.target.files?.[0]?.name || "")}/></label>}
        <Button type="submit" disabled={busy}>{busy?"Working…":submit}<ArrowRight size={16}/></Button>
      </form>}
      <div className="access-links">
        {mode!=="login" && <button className="link-button" onClick={()=>change("login")}>Back to sign in</button>}
        {mode==="login" && <><button className="link-button" onClick={()=>change("register")}>Register a company</button><button className="link-button" onClick={()=>change("forgot")}>Forgot password?</button>
          <button className="link-button" onClick={()=>change("resend")}>Resend verification</button><button className="link-button" onClick={()=>change("document")}>Update verification document</button></>}
      </div>
    </section>
  </main>;
}
