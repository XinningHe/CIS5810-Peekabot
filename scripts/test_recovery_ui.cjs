/* Live REST + mocked DOM/camera integration. This is not a visual browser test. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const base = process.argv[2];
if (!base) throw new Error("Pass the running service URL");
const assets = path.join(__dirname, "../peekabot/demo/static");
let targetVisible = true, cameraStopped = false;
const timeouts = [];
const image = () => {
  const width=160, height=90, data=new Uint8ClampedArray(width*height*4);
  for(let i=0;i<data.length;i+=4){data[i]=data[i+1]=data[i+2]=30;data[i+3]=255;}
  if(targetVisible) for(let y=0;y<24;y++)for(let x=0;x<24;x++){
    const i=((20+y)*width+30+x)*4;
    data[i]=50+(x*71+y*31)%130;data[i+1]=40+(x*17+y*73)%130;data[i+2]=60+(x*53+y*11)%130;
  }
  return {width,height,data};
};
function element(id="") {
  const node={id,textContent:"",value:"",disabled:false,dataset:{},children:[],width:640,height:360,readyState:2,draws:0,
    appendChild(child){this.children.push(child);if(child.selected)this.value=child.value;},
    replaceChildren(){this.children=[];},
    getBoundingClientRect(){return {left:0,top:0,width:this.width,height:this.height};},
    setPointerCapture(){},async play(){},
  };
  const ctx=new Proxy({drawImage(){node.draws++;},getImageData(){return image();}}, {
    get(target,key){return key in target?target[key]:(()=>{});},set(target,key,value){target[key]=value;return true;},
  });
  node.getContext=()=>ctx;
  return node;
}
const ids=[...fs.readFileSync(path.join(assets,"index.html"),"utf8").matchAll(/id="([^"]+)"/g)].map(x=>x[1]);
const nodes=Object.fromEntries(ids.map(id=>[id,element(id)]));
nodes.map.width=720;nodes.map.height=480;
const stream={getTracks:()=>[{stop(){cameraStopped=true;}}],getVideoTracks:()=>[{getSettings:()=>({deviceId:"external"})}]};
const context=vm.createContext({
  document:{getElementById:id=>nodes[id],createElement:()=>element()},
  window:{addEventListener(){}},
  navigator:{mediaDevices:{async getUserMedia(){cameraStopped=false;return stream;},async enumerateDevices(){return [{kind:"videoinput",deviceId:"external",label:"Test external webcam"}];}}},
  fetch:(url,options)=>fetch(base+url,options),
  setTimeout(fn,ms){const timer=setTimeout(fn,ms);timer.unref();timeouts.push(timer);return timer;},
  requestAnimationFrame(){}, console, Date, Math, Promise, Number, Float64Array,
});
vm.runInContext(fs.readFileSync(path.join(assets,"tracker.js"),"utf8"),context);
vm.runInContext(fs.readFileSync(path.join(assets,"ui.js"),"utf8"),context);
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function waitFor(predicate,message){
  const deadline=Date.now()+5000;
  while(Date.now()<deadline){if(predicate())return;await sleep(40);}
  throw new Error(message+"; UI error="+nodes.error.textContent+"; state="+nodes.state.textContent);
}
(async()=>{
  try {
    await waitFor(()=>nodes.state.textContent==="IDLE","Initial state unavailable");
    assert.equal(nodes.track.disabled,false);
    await nodes.track.onclick();
    await waitFor(()=>nodes.state.textContent==="TRACK","Simulation did not track");
    await nodes.occlude.onclick();
    await waitFor(()=>nodes.state.textContent==="MOVE","Simulation did not plan");
    assert.equal(nodes.ack.disabled,false);
    while(nodes.state.textContent!=="TRACK"){
      if(!nodes.ack.disabled)await nodes.ack.onclick();
      await sleep(220);
    }
    assert.equal(nodes.ack.disabled,true);
    await nodes.start.onclick();
    assert.equal(nodes.mode.textContent,"webcam");
    assert.equal(nodes.track.disabled,true);
    nodes.live.onpointerdown({clientX:120,clientY:80,pointerId:1});
    nodes.live.onpointermove({clientX:216,clientY:176,pointerId:1});
    nodes.live.onpointerup();
    assert.equal(nodes.track.disabled,false);
    await nodes.track.onclick();
    await waitFor(()=>nodes.state.textContent==="TRACK","Webcam patch did not confirm");
    assert.ok(nodes.saved.draws>0);
    const referenceDraws=nodes.saved.draws;
    targetVisible=false;
    await waitFor(()=>nodes.state.textContent==="MOVE","Webcam occlusion did not plan");
    assert.equal(nodes.saved.draws,referenceDraws);
    targetVisible=true;
    await waitFor(()=>nodes.state.textContent==="TRACK","Reappearance did not recover");
    assert.equal(nodes.ack.disabled,true);
    assert.equal(nodes.saved.draws,referenceDraws);
    assert.match(nodes["match-status"].textContent,/matched/);
    nodes.stop.onclick();
    assert.equal(cameraStopped,true);
    console.log("UI logic: simulation and webcam selection → frozen reference → match → occlusion → route → recovery passed");
  } finally {for(const timer of timeouts)clearTimeout(timer);}
})().catch(error=>{console.error(error);process.exitCode=1;});
