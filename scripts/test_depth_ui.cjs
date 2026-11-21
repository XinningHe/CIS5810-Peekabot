/* Injected metadata guards; no model or physical accuracy claim. */
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const elements=new Map(),images=[],calls=[];
const ctx=new Proxy({}, {get:(t,k)=>t[k]||(()=>{}),set:(t,k,v)=>(t[k]=v,true)});
function element(id){if(!elements.has(id))elements.set(id,{value:'',getContext:()=>ctx});return elements.get(id);}
const sandbox={element,current:null,Image:class{constructor(){this.naturalWidth=240;this.naturalHeight=160;images.push(this);}},pipelineCommand:(action,body)=>calls.push({action,body})};
vm.createContext(sandbox);vm.runInContext(fs.readFileSync('peekabot/web/static/depth.js','utf8'),sandbox);
function render(state){sandbox.current=state;sandbox.renderDepth(state);}
render({});assert.equal(element('depth-range').textContent,'Surface range: unavailable');
const state={pipeline:{run_id:'r',image_size:[240,160],status:'running',depth:{status:'running',stale:false,measurement:{frame_id:1,selection_id:'s',valid:true,range_m:null,forward_depth_m:2,age_s:.2,reason:'forward_only_missing_intrinsics',sample_count:121,coverage:1,spread_m:0}}}};
render(state);assert.equal(element('depth-range').textContent,'Surface range: unavailable');assert.match(element('depth-forward').textContent,/2.000 m/);
element('depth-select').onclick();sandbox.handleDepthClick({clientX:120,clientY:160},{frame_token:'token'},{width:240,height:160},{left:0,top:0,width:480,height:320});
assert.equal(calls.at(-1).action,'depth/select');assert.deepEqual(Array.from(calls.at(-1).body.pixel),[60,80]);
const old=images[0];render({pipeline:{...state.pipeline,depth:{...state.pipeline.depth,stale:true,measurement:{...state.pipeline.depth.measurement,valid:false,forward_depth_m:null}}}});old.onload();assert.equal(element('depth-frame').hidden,true);assert.equal(element('depth-forward').textContent,'Forward depth: unavailable');
render({pipeline:{...state.pipeline,status:'stopped'}});assert.equal(element('depth-select').disabled,true);
console.log('PASS: missing intrinsics, stale values/images, click scaling and lifecycle guards');
const staleLive={...state.pipeline.depth.measurement,valid:false,forward_depth_m:null,reason:'stale',age_s:3};
const historical={...state.pipeline.depth.measurement,age_s:3};
render({pipeline:{...state.pipeline,depth:{...state.pipeline.depth,stale:true,measurement:staleLive,historical_measurement:historical}}});
assert.match(element('depth-forward').textContent,/Last frame estimate \(STALE\): Forward depth: 2.000 m/);
assert.match(element('depth-quality').textContent,/Not valid for live decisions/);
assert.equal(element('depth-range').textContent,'Surface range: unavailable');
images.at(-1).onload();assert.equal(element('depth-frame').hidden,false);
render({pipeline:{...state.pipeline,status:'stopped',depth:{...state.pipeline.depth,stale:true,measurement:staleLive,historical_measurement:historical}}});
assert.equal(element('depth-forward').textContent,'Forward depth: unavailable');
assert.equal(element('depth-frame').hidden,true);
element('depth-input-size').value='364';element('depth-enable').onclick();
assert.equal(calls.at(-1).body.input_size,364);
console.log('PASS: historical stale estimate/exact image, stop clearing, configurable input size');
