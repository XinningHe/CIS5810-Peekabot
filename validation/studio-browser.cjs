const assert=require("node:assert/strict");const {chromium}=require("playwright");
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on("pageerror",e=>errors.push(e.message));
  let s={run:null,stage:"idle",status:"idle",completed:[],saved:[],busy:false,scan_count:0,pipeline_status:"off",runtime:{atlas:{configured:true},reconstruction:{configured:true}},cloud:false};
  const cloud={points:[[0,0,0],[1,0,0],[0,1,1]],colors:[[255,0,0],[0,255,0],[0,0,255]],cameras:[[0,0,-1]],frames:[{index:0,source:"view.png",valid_fraction:1,frustum:[[0,0,0],[1,0,0],[1,1,0],[0,1,0]]}],metric:false,reconstruction:{input_rgb_verified:true,valid_fraction:1}};
  const png=Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aT9sAAAAASUVORK5CYII=","base64");
  await page.route("**/api/v1/**",async route=>{
   const u=new URL(route.request().url()),p=u.pathname;
   if(p.endsWith("/status"))return route.fulfill({json:s});
   if(p.endsWith("/action")){const b=route.request().postDataJSON();if(b.task==="new")s={...s,run:"scene-test"};if(b.task==="reconstruct"){assert.equal(b.max_views,6);s={...s,completed:["scan","reconstruct"],cloud:true,cloud_revision:"1"};}return route.fulfill({json:s});}
   if(p.endsWith("/import-video")){assert.equal(u.searchParams.get("static_room"),"true");s={...s,completed:["scan"],scan_count:3,scan_source:"video"};return route.fulfill({json:s});}
   if(p.endsWith("/cloud"))return route.fulfill({json:cloud});
   if(p.endsWith("/pipeline/start")){assert.equal(route.request().postDataJSON().independent_preview,true);s={...s,pipeline_status:"running"};return route.fulfill({json:{}});}
   if(p.endsWith("/pipeline/stop")){s={...s,pipeline_status:"off"};return route.fulfill({json:{}});}
   if(p.endsWith("/state"))return route.fulfill({json:{epoch:0,pipeline:{status:s.pipeline_status,run_id:"camera-test",frame_token:"frame-test",frame_id:1,tracks:[],preview_enabled:true,preview:{ready:true,stale:false,width:1920,height:1080}}}});
   if(p.endsWith("/live.mjpg")||p.includes("/frames/"))return route.fulfill({contentType:"image/png",body:png});
   return route.fulfill({status:404,body:""});
  });
  await page.goto(process.env.PEEKABOT_URL||"http://localhost:8000/peekabot");
  await page.waitForFunction(()=>document.querySelector("#connection").dataset.online==="true");
  assert.equal(await page.locator("nav").count(),0);
  await page.locator("#file").setInputFiles({name:"room.mov",mimeType:"video/quicktime",buffer:Buffer.from("test")});
  assert.equal(await page.locator("#continue").isEnabled(),false);await page.locator("#static").check();await page.locator("#continue").click();
  await page.getByRole("button",{name:"Reconstruct",exact:true}).waitFor();
  await page.getByRole("button",{name:"Reconstruct",exact:true}).click();
  await page.waitForFunction(()=>document.querySelector("#metric").textContent==="Scale unvalidated");
  await page.evaluate(()=>{window.originalWorld=document.querySelector("#world");});
  await page.getByRole("button",{name:"Start camera",exact:true}).click();
  await page.locator("#raw-live").waitFor({state:"visible"});
  await page.locator("#frames .frame").first().click();
  assert.equal(await page.locator("#inspector").isVisible(),true);assert.equal(await page.locator("#raw-live").isVisible(),true);
  assert.equal(await page.evaluate(()=>window.originalWorld===document.querySelector("#world")),true);
  assert.match(await page.locator("#source-caption").textContent(),/1920 × 1080/);
  await page.getByRole("button",{name:"Stop camera",exact:true}).click();
  await page.locator("#raw-live").waitFor({state:"hidden"});
  assert.equal(await page.locator("#raw-live").getAttribute("src"),null);
  await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.deepEqual(errors,[]);console.log("PASS: continuous workflow, native preview, retained world, timeline selection, stop");
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
