export const liveActive=s=>["starting","running","stopping"].includes(s.pipeline_status);
export function gates(s,pending=false){
  const idle=!!s.runtime&&!pending&&!s.busy&&!liveActive(s);
  return {load:idle,import:idle,stop:!!s.busy&&!pending};
}
export function artifactKey(s){
  if(!s.run||!s.cloud||s.busy&&["import_scene","import","reconstruct","align"].includes(s.stage))return null;
  if(!s.completed?.some(stage=>["import_scene","reconstruct"].includes(stage)))return null;
  return s.run+":"+String(s.cloud_revision??s.completed.join(","));
}
export function checkedScene(f){if(!f||!f.name.toLowerCase().endsWith(".zip")||!f.size||f.size>64*1024*1024)throw Error("Select a Peekabot scene ZIP (max 64 MiB).");return f;}
export function stageLabel(s){if(s.busy)return "Working";if(s.error)return "Job failed";return artifactKey(s)?"Ready":"";}
export function validateCloud(c){const vec=v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite);if(!c||!Array.isArray(c.points)||!Array.isArray(c.colors)||c.points.length!==c.colors.length||c.points.length>36000||!c.points.every(vec)||!c.colors.every(vec))throw Error("Invalid point cloud preview");return c;}
export class Api{
  async json(path,opts={}){const r=await fetch(path,{cache:"no-store",...opts});let j;try{j=await r.json();}catch{throw Error("Invalid local server response ("+r.status+")");}if(!r.ok)throw Error(typeof j.detail==="string"?j.detail:"Request rejected ("+r.status+")");return j;}
  status(){return this.json("/api/v1/atlas/status");} state(){return this.json("/api/v1/state");} cloud(){return this.json("/api/v1/atlas/asset/cloud");}
  post(path,body){return this.json(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});}
  action(body){return this.post("/api/v1/atlas/action",body);}pipeline(action,body){return this.post("/api/v1/pipeline/"+action,body);}
  // The external-scene backend owns archive validation and atomic session creation.
  // No browser-side geometry certification or conversion.
  async importScene(run,file){
    checkedScene(file);
    return this.json("/api/v1/atlas/import-scene?run="+encodeURIComponent(run||""),{method:"POST",headers:{"Content-Type":"application/zip"},body:file});
  }
}
export class Store{
  constructor(api){this.api=api;this.state={};this.cloud=null;this.key=null;this.pending=false;this.online=false;this.error="";this.listeners=new Set();this.version=0;this.loading=null;this.failed=null;}
  subscribe(fn){this.listeners.add(fn);return ()=>this.listeners.delete(fn);}
  emit(){for(const f of this.listeners){try{f(this);}catch(e){console.error(e);}}}
  accept(s){const key=artifactKey(s);if(key!==this.key){this.key=key;this.cloud=null;this.loading=null;this.failed=null;}this.state=s;this.online=true;this.emit();if(key&&!this.cloud&&!this.loading&&this.failed!==key)this.loadCloud(key);}
  async loadCloud(key){const ticket={};this.loading=ticket;this.emit();try{const c=validateCloud(await this.api.cloud()),s=await this.api.status();if(this.loading!==ticket)return;if(artifactKey(s)!==key){this.loading=null;if(!this.pending)this.accept(s);return;}if(this.key===key)this.cloud=c;}catch(e){if(this.loading===ticket){this.error=e.message;this.failed=key;}}finally{if(this.loading===ticket){this.loading=null;this.emit();}}}
  async run(fn){if(this.pending)return false;this.pending=true;this.version++;this.error="";this.emit();try{const s=await fn();if(s)this.accept(s);return true;}catch(e){this.error=String(e.message||e);return false;}finally{this.pending=false;this.emit();}}
  async poll(){const v=this.version;if(this.pending)return;try{const s=await this.api.status();if(v===this.version&&!this.pending){if(!this.online)this.error="";this.accept(s);}}catch(e){if(v===this.version&&!this.pending){this.online=false;this.error="Local server unavailable: "+e.message;this.emit();}}}
}
/** Modules contribute to a single experiment; the shell owns media and navigation. */
export class Registry{
  constructor(){this.modules=new Map();}
  register(m){if(!m.id||!m.label||typeof m.render!=="function"||this.modules.has(m.id))throw Error("Invalid or duplicate module");this.modules.set(m.id,m);return this;}
  get(id){return this.modules.get(id);}
  collect(ctx){const result={actions:[],steps:[],notes:[]};for(const m of this.modules.values()){const c=m.render(ctx)||{};for(const k of Object.keys(result))if(c[k])result[k].push(...c[k]);}return result;}
}
export function evidenceMode(s,online){return !online?"offline":liveActive(s)?"live":"idle";}

