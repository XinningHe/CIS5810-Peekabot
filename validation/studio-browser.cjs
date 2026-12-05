const assert=require("node:assert/strict");const {chromium}=require("playwright");
(async()=>{const browser=await chromium.launch({headless:true});try{
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on("pageerror",e=>errors.push(e.message));
let s={run:null,stage:"idle",completed:[],saved:[],busy:false,pipeline_status:"off",runtime:{atlas:{configured:true}},cloud:false};
const cloud={points:[[0,0,0],[1,0,0],[0,1,1]],colors:[[255,0,0],[0,255,0],[0,0,255]],cameras:[],metric:false,demo:true,map_id:"m",display_geometry:{schema:"peekabot-display-voxels/1",origin:[-1,-1,0],resolution:.2,cells:[[0,0,0]],map_bounds:[[-1,-1,0],[1,1,2]]},planning_grid:{schema:"atlas-planning-grid/1",map_id:"m",grid_id:"a".repeat(64),origin:[-1,-1,0],resolution:1,shape:[2,2],rows:["33","33"]},occupancy_surface:{schema:"atlas-occupied-surface/1",map_id:"m",grid_id:"a".repeat(64),origin:[-1,-1,0],resolution:1,shape:[2,2,2],cutaway:{rects:[[2,1,1,0,0,1]]},full:{rects:[[2,1,1,0,0,1]]}}};
const png=Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aT9sAAAAASUVORK5CYII=","base64");
await page.route("**/api/v1/**",async route=>{const p=new URL(route.request().url()).pathname;
if(p.endsWith("/status"))return route.fulfill({json:s});
if(p.endsWith("/import-scene")){assert.equal(route.request().headers()["content-type"],"application/zip");assert.equal(new URL(route.request().url()).searchParams.get("run"),s.run||"");s={...s,run:"scene-test",cloud:true,cloud_revision:"1",completed:["import_scene"]};return route.fulfill({json:s});}
if(p.endsWith("/cloud"))return route.fulfill({json:cloud});
if(p.endsWith("/pipeline/start")){assert.equal(route.request().postDataJSON().independent_preview,true);s={...s,pipeline_status:"running"};return route.fulfill({json:{}});}
if(p.endsWith("/pipeline/stop")){s={...s,pipeline_status:"off"};return route.fulfill({json:{}});}
if(p.endsWith("/state"))return route.fulfill({json:{epoch:0,pipeline:{status:s.pipeline_status,run_id:"camera-test",frame_token:"frame-test",tracks:[],preview_enabled:true,preview:{ready:true,stale:false,width:1920,height:1080}}}});
if(p.endsWith("/live.mjpg"))return route.fulfill({contentType:"image/png",body:png});
return route.fulfill({status:404,body:""});});
const url=process.env.PEEKABOT_URL||(process.env.BASE_URL?new URL("/peekabot",process.env.BASE_URL).href:"http://localhost:8000/peekabot");
for(const alias of ["/","/active-perception"]){const r=await page.request.get(new URL(alias,url).href,{maxRedirects:0});assert.equal(r.status(),307);assert.equal(r.headers().location,"/peekabot");}
for(const retired of ["index.html","active_perception.html","map.js","pipeline.js"]){const r=await page.request.get(new URL("/assets/"+retired,url).href);assert.equal(r.status(),404);}
await page.goto(url);await page.waitForFunction(()=>document.querySelector("#connection").dataset.online==="true");
assert.equal(await page.getByRole("button",{name:/scan webcam|reconstruct|import video/i}).count(),0);assert.equal(await page.locator("nav").count(),0);assert.equal(await page.locator(".source #live").count(),1);assert.equal(await page.locator("#source-world").count(),1);
await page.locator("#file").setInputFiles({name:"room.zip",mimeType:"application/zip",buffer:Buffer.from("test")});await page.waitForFunction(()=>document.querySelector("#metric").textContent==="Estimated scene");
await page.evaluate(()=>{window.originalWorld=document.querySelector("#world");});
await page.getByRole("button",{name:"Preview camera",exact:true}).click();await page.locator("#raw-live").waitFor({state:"visible"});
await page.getByRole("button",{name:"Expand map",exact:true}).click();
assert.equal(await page.locator("#workspace").evaluate(e=>e.classList.contains("map-focus")),true);
assert.equal(await page.locator(".source-cloud-pane").isVisible(),false);
assert.equal(await page.locator("#raw-live").isVisible(),true);
await page.keyboard.press("Escape");
assert.equal(await page.locator(".source-cloud-pane").isVisible(),true);
assert.equal(await page.evaluate(()=>window.originalWorld===document.querySelector("#world")),true);assert.match(await page.locator("#source-caption").textContent(),/1920 × 1080/);
assert.equal(await page.locator("#actions").getByRole("button",{name:"Import scene",exact:true}).isEnabled(),false);
await page.getByRole("button",{name:"Stop camera",exact:true}).click();await page.locator("#raw-live").waitFor({state:"hidden"});assert.equal(await page.locator("#raw-live").getAttribute("src"),null);
await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);assert.deepEqual(errors,[]);console.log("PASS: external scene, persistent world, native camera, exclusive import, mobile layout");
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
