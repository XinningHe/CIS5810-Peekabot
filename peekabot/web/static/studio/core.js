export const liveActive=s=>["starting","running","stopping"].includes(s.pipeline_status);
export function gates(s,pending=false){
  const done=new Set(s.completed||[]),idle=!!s.runtime&&!pending&&!s.busy&&!liveActive(s),atlas=!!s.runtime?.atlas?.configured,map=!!s.runtime?.reconstruction?.configured;
  return {new:idle,load:idle,sceneImport:idle,import:idle&&atlas&&!done.has("scan")&&!done.has("import_scene"),scan:idle&&atlas&&!done.has("scan")&&!done.has("import_scene"),reconstruct:idle&&atlas&&map&&done.has("scan")&&!done.has("align"),refresh:idle&&atlas&&done.has("reconstruct"),stop:!pending&&!!s.busy};
}
export function artifactKey(s){return s.run&&s.cloud&&(s.completed?.includes("reconstruct")||s.completed?.includes("import_scene"))?s.run+":"+String(s.cloud_revision??s.completed.join(",")):null;}
export function checkedVideo(f){const ext=f.name.split(".").pop().toLowerCase();if(!["mov","mp4","m4v","avi"].includes(ext)||!f.size||f.size>512*1024*1024)throw Error("Choose a nonempty MOV, MP4, M4V or AVI (maximum 512 MiB).");return ext;}
export function stageLabel(s){if(s.busy)return ({scan:s.scan_source==="video"?"Extracting video views":"Capturing room",reconstruct:"Reconstructing geometry",refresh_preview:"Refreshing preview",calibrate:"Calibrating camera",align:"Validating metric geometry",track:"Tracking"})[s.stage]||"Working";if(s.error)return "Job failed";return s.completed?.includes("import_scene")?"Imported demo scene ready":s.completed?.includes("reconstruct")?"Scene ready":s.completed?.includes("scan")?"Views ready to reconstruct":s.run?"Ready to capture":"Choose a source";}
export function validateCloud(c){const vec=v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite);if(!c||!Array.isArray(c.points)||!Array.isArray(c.colors)||c.points.length!==c.colors.length||c.points.length>36000||!c.points.every(vec)||!c.colors.every(vec))throw Error("Invalid point cloud preview");return c;}
export class Api{
  async json(path,opts={}){const r=await fetch(path,{cache:"no-store",...opts});let j;try{j=await r.json();}catch{throw Error("Invalid local server response ("+r.status+")");}if(!r.ok)throw Error(typeof j.detail==="string"?j.detail:"Request rejected ("+r.status+")");return j;}
  status(){return this.json("/api/v1/atlas/status");} state(){return this.json("/api/v1/state");} cloud(){return this.json("/api/v1/atlas/asset/cloud");}
  post(path,body){return this.json(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});}
  action(body){return this.post("/api/v1/atlas/action",body);}pipeline(action,body){return this.post("/api/v1/pipeline/"+action,body);}
  importScene(run,file){if(!file.name.toLowerCase().endsWith(".zip")||!file.size||file.size>64*1024*1024)throw Error("Choose a Peekabot scene ZIP (maximum 64 MiB).");return this.json("/api/v1/atlas/import-scene?"+new URLSearchParams({run:run||""}),{method:"POST",body:file});}
  upload(run,file,keyframes){const q=new URLSearchParams({run,extension:checkedVideo(file),keyframes:String(keyframes),static_room:"true"});return this.json("/api/v1/atlas/import-video?"+q,{method:"POST",body:file});}
}
export class Store{
  constructor(api){this.api=api;this.state={};this.cloud=null;this.key=null;this.pending=false;this.online=false;this.error="";this.listeners=new Set();this.version=0;this.loading=null;this.failed=null;}
  subscribe(fn){this.listeners.add(fn);return ()=>this.listeners.delete(fn);}
  emit(){for(const f of this.listeners){try{f(this);}catch(e){console.error(e);}}}
  accept(s){const key=artifactKey(s);if(key!==this.key){this.key=key;this.cloud=null;this.loading=null;this.failed=null;}this.state=s;this.online=true;this.emit();if(key&&!this.cloud&&!this.loading&&this.failed!==key)this.loadCloud(key);}
  async loadCloud(key){const ticket={};this.loading=ticket;try{const c=validateCloud(await this.api.cloud()),s=await this.api.status();if(this.loading!==ticket)return;if(artifactKey(s)!==key){this.loading=null;if(!this.pending)this.accept(s);return;}if(this.key===key)this.cloud=c;}catch(e){if(this.loading===ticket){this.error=e.message;this.failed=key;}}finally{if(this.loading===ticket){this.loading=null;this.emit();}}}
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
export function evidenceMode(s,online){return !online?"offline":liveActive(s)?"live":"capture";}

