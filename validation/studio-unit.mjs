import assert from "node:assert/strict";import{readFile}from"node:fs/promises";
const load=async name=>import("data:text/javascript;base64,"+Buffer.from(await readFile(new URL("../peekabot/web/static/studio/"+name,import.meta.url))).toString("base64"));
const{gates,artifactKey,checkedVideo,Store,Registry}=await load("core.js"),{bounds,basis,view,projection,cameraLines}=await load("scene.js");
const s={run:"r",runtime:{atlas:{configured:true},reconstruction:{configured:true}},completed:[],pipeline_status:"off"};
assert.equal(gates(s).import,true);assert.equal(gates(s).reconstruct,false);assert.equal(gates({...s,busy:true}).stop,true);assert.equal(gates({...s,pipeline_status:"running"}).scan,false);assert.equal(gates({...s,completed:["scan"]}).reconstruct,true);assert.equal(gates({...s,completed:["scan","reconstruct","align"]}).reconstruct,false);assert.equal(artifactKey({...s,cloud:true}),null);assert.equal(artifactKey({...s,cloud:true,completed:["reconstruct"],cloud_revision:"1"}),"r:1");assert.equal(checkedVideo({name:"room.MOV",size:1}),"mov");assert.throws(()=>checkedVideo({name:"bad.exe",size:1}));assert.throws(()=>checkedVideo({name:"room.mov",size:600*1024*1024}));assert.deepEqual(bounds([[0,0,0],[2,4,6]]).center,[1,2,3]);const b=basis(.4,.6);assert.ok(Math.abs(b.right.reduce((sum,x,i)=>sum+x*b.up[i],0))<1e-9);assert.ok(view([0,0,0],b).every(Number.isFinite));assert.ok(projection(1,.01,100).every(Number.isFinite));assert.equal(cameraLines({cameras:[[0,0,0],[1,0,0]],frames:[]}).positions.length,6);const reg=new Registry().register({id:"x",label:"X",render(){}});assert.throws(()=>reg.register({id:"x",label:"X",render(){}}));let resolve;const st=new Store({cloud:()=>new Promise(r=>resolve=r),status:async()=>s});st.accept({...s,cloud:true,completed:["reconstruct"],cloud_revision:"1"});st.accept(s);resolve({points:[],colors:[]});await Promise.resolve();await Promise.resolve();assert.equal(st.cloud,null);console.log("PASS: workflow gates, artifact revision, video limits, matrices, frustums, registry, stale response");

const {evidenceMode}=await load("core.js");
assert.equal(evidenceMode({pipeline_status:"running"},true),"live");
assert.equal(evidenceMode({pipeline_status:"starting"},true),"live");
assert.equal(evidenceMode({pipeline_status:"stopping"},true),"live");
assert.equal(evidenceMode({pipeline_status:"off"},true),"capture");
assert.equal(evidenceMode({pipeline_status:"running"},false),"offline");
const combined=new Registry().register({id:"a",label:"A",render:()=>({actions:[1],notes:["a"]})}).register({id:"b",label:"B",render:()=>({actions:[2],steps:[3]})});
assert.deepEqual(combined.collect({}),{actions:[1,2],steps:[3],notes:["a"]});
console.log("PASS: continuous evidence policy and composable modules");
