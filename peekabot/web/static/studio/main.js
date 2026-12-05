import {recoveryView,renderRecovery} from "./recovery.js";
import {Api,Store,Registry,gates,stageLabel,checkedScene,evidenceMode} from "./core.js";
import {Scene} from "./scene.js";
import {Evidence} from "./evidence.js";
import {sceneImport,observe,targetSelection} from "./workspaces.js";
const el=id=>document.getElementById(id),api=new Api(),store=new Store(api),registry=new Registry().register(sceneImport).register(observe).register(targetSelection);
let mode=null,lastCloud=undefined,lastRun=undefined,savedKey="",actionKey="",graphicsError="";
const scene=new Scene(el("world"),msg=>{graphicsError=msg;queueMicrotask(render);}),evidence=new Evidence(el,api);
function number(id,min,max){const n=el(id).valueAsNumber;if(!Number.isInteger(n)||n<min||n>max)throw Error("Invalid "+id);return n;}
const allow=()=>gates(store.online?store.state:{},store.pending),act=body=>store.run(()=>api.action(body));
function actions(items){const key=JSON.stringify(items.map(({label,enabled,primary,stop})=>({label,enabled,primary,stop})));if(actionKey!==key){actionKey=key;el("actions").replaceChildren(...items.map(i=>{const b=document.createElement("button");b.textContent=i.label;b.className=i.primary?"primary":i.stop?"stop":"";b.disabled=!i.enabled;return b;}));}Array.from(el("actions").children).forEach((b,i)=>b.onclick=items[i].run);}
const choose=()=>{if(allow().import)el("file").click();};
function importFile(file){if(!allow().import)return;store.run(async()=>{checkedScene(file);return api.importScene(store.state.run,file);});}
el("file").onchange=()=>{const f=el("file").files?.[0];el("file").value="";if(f)importFile(f);};el("choose").onclick=choose;
const drop=el("drop-zone");drop.ondragover=e=>{e.preventDefault();if(allow().import)drop.classList.add("dragover");};drop.ondragleave=()=>drop.classList.remove("dragover");drop.ondrop=e=>{e.preventDefault();drop.classList.remove("dragover");const f=e.dataTransfer.files?.[0];if(f)importFile(f);};
el("load").onclick=()=>{if(allow().load&&el("saved").value)act({task:"load",run:el("saved").value});};el("saved").onchange=render;
function toggle(b,s,force){const on=force??el(s).hidden;el(s).hidden=!on;el(b).setAttribute("aria-expanded",String(on));}
el("settings-toggle").onclick=()=>toggle("settings-toggle","settings");el("settings-close").onclick=()=>toggle("settings-toggle","settings",false);el("layers-toggle").onclick=()=>toggle("layers-toggle","layers");document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!el("settings").hidden){toggle("settings-toggle","settings",false);el("settings-toggle").focus();}});
el("fit").onclick=()=>scene.fit();el("top").onclick=()=>scene.orient(true);el("orbit").onclick=()=>scene.orient(false);for(const id of ["points","cameras","density","size"])el(id).oninput=()=>{scene.configure({points:el("points").checked,cameras:el("cameras").checked,density:Number(el("density").value),size:Number(el("size").value)});render();};
const splitter=el("splitter"),workspace=el("workspace");let split=.5,drag=false;function setSplit(x){split=Math.max(.28,Math.min(.72,x));workspace.style.setProperty("--split","minmax(0,"+split*100+"fr) 8px minmax(0,"+(1-split)*100+"fr)");splitter.setAttribute("aria-valuenow",String(Math.round(split*100)));}setSplit(.5);splitter.onpointerdown=e=>{drag=true;splitter.setPointerCapture(e.pointerId);};splitter.onpointermove=e=>{if(drag){const r=workspace.getBoundingClientRect();setSplit((e.clientX-r.left)/r.width);}};for(const ev of ["pointerup","pointercancel","lostpointercapture"])splitter.addEventListener(ev,()=>drag=false);splitter.onkeydown=e=>{if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();setSplit(split+(e.key==="ArrowLeft"?-.03:.03));}};
function renderEvidence(s){
  const next=evidenceMode(s,store.online);
  if(next!==mode){evidence.leave();mode=next;}
  el("analysis").hidden=mode!=="live";
  if(mode==="live"){evidence.live().then(()=>{if(mode==="live"&&!recoveryView(store.state,store.cloud,store.online).target)el("target").textContent=evidence.targetLabel;});return;}
  evidence.empty(mode==="offline"?"Disconnected":"Camera off",mode==="offline"?"Reconnect to the local server.":"Start camera to observe.");
  el("source-state").textContent=mode==="offline"?"Offline":"Off";el("source-caption").textContent="No live image";el("camera-evidence").textContent="—";
}
function render(){
  const s=store.state,c=store.cloud,a=allow();
  if(s.run!==lastRun){lastRun=s.run;el("camera").value=s.camera??0;}
  el("connection").dataset.online=String(store.online);el("connection").textContent=store.online?"Local":"Offline";
  el("scene-name").textContent=s.run?(s.completed?.includes("import_scene")?"Imported ":"Scene ")+s.run.slice(0,8):"No scene";
  el("status").textContent=store.pending?"Working…":stageLabel(s);
  el("error").textContent=store.error||s.error||graphicsError||"";el("error").hidden=!el("error").textContent;
  const saved=s.saved||[],key=JSON.stringify(saved);
  if(savedKey!==key){const prev=el("saved").value;savedKey=key;el("saved").replaceChildren(new Option("Saved scenes",""),...saved.filter(v=>v.run&&v.completed?.some(stage=>["import_scene","reconstruct"].includes(stage))).map(v=>new Option(v.run.slice(0,8)+(v.completed.includes("import_scene")?" · imported":""),v.run)));if(saved.some(v=>v.run===prev))el("saved").value=prev;}
  el("load").disabled=!a.load||!el("saved").value;el("saved").disabled=!a.load;el("choose").disabled=!a.import;
  if(c!==lastCloud){lastCloud=c;scene.setCloud(c);}
  const ready=!!c?.points?.length&&!graphicsError;
  el("world-empty").hidden=ready;el("world-tools").hidden=!ready;el("layers-toggle").disabled=!ready;
  el("choose").hidden=!!graphicsError||!!store.pending||!!s.busy;
  el("world-title").textContent=graphicsError?"Graphics unavailable":store.pending||store.loading?"Loading scene…":c?"No valid geometry":"Import a scene";
  el("world-text").textContent=graphicsError?"See diagnostics.":store.pending||store.loading?"":c?"The scene preview contains no points.":"Drop a Peekabot scene package here.";
  el("metric").textContent=c?(c.demo===true?"Estimated scene":c.metric===true?"Metric validated":"Scale unvalidated")+(store.online?"":" · cached"):"No scene";
  el("metric").style.color=c&&c.metric!==true?"var(--warn)":"";
  el("world-caption").textContent=c?(el("points").checked?Math.min(c.points.length,Number(el("density").value)).toLocaleString()+" preview points":"Geometry hidden")+(c.demo===true?" · estimated metres":"")+" · Orbit / pan / zoom":"No geometry";
  // A verified pose must come from the server. An assumed demo pose must not
  // be labeled as measured. No invented target or recovery states.
  const spatial=recoveryView(s,c,store.online);
  el("pose").textContent=spatial.pose;
  el("target").textContent=spatial.target||(mode==="live"?evidence.targetLabel:"—");
  el("recovery").textContent=spatial.recovery;
  renderRecovery(scene,spatial);
  el("runtime").textContent=s.runtime?.atlas?.configured?"Atlas connected":"Atlas runtime unavailable";el("log").textContent=[...(c?.reconstruction?.warnings||[]),s.log||""].filter(Boolean).join("\n");
  renderEvidence(s);
  const r=registry.collect({el,api,store,scene,mode,allow:a,act,choose,number});
  actions(r.actions);el("integration").textContent=r.notes.join(" ");el("integration").hidden=!r.notes.length;
}
el("live").onclick=event=>{
  if(!store.online||store.pending||mode!=="live")return;
  const selection=evidence.selection(event);if(!selection)return;
  evidence.invalidateSelection();
  store.run(async()=>{await api.pipeline("enroll",selection);return api.status();});
};
store.subscribe(render);render();(async function poll(){await store.poll();setTimeout(poll,600);})();window.addEventListener("pagehide",()=>evidence.reset());
