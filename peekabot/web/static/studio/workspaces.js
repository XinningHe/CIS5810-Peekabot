/** Independent feature modules contribute to one persistent scene. */
export const sceneImport={
 id:"scene",label:"Scene",
 render(ctx){
  const {store,allow,choose,act}=ctx;
  const actions=[{label:"Import scene",primary:!store.cloud,enabled:allow.import,run:choose}];
  if(store.state.busy)actions.push({label:"Stop job",stop:true,enabled:allow.stop,run:()=>act({task:"stop"})});
  return {actions};
 }
};
export const observe={
 id:"observe",label:"Camera",
 render(ctx){
  const {store,el,api}=ctx,s=store.state,occupied=["starting","running","stopping"].includes(s.pipeline_status);
  return {actions:occupied?[{label:"Stop camera",stop:true,enabled:store.online&&!store.pending&&s.pipeline_status!=="stopping",run:()=>store.run(async()=>{const p=await api.state();if(!p.pipeline?.run_id)throw Error("No active camera");await api.pipeline("stop",{epoch:p.epoch,run_id:p.pipeline.run_id});return api.status();})}]:[{label:"Start camera",primary:!!store.cloud,enabled:store.online&&!store.pending&&!s.busy,run:()=>store.run(async()=>{const p=await api.state();await api.pipeline("start",{epoch:p.epoch,source:"webcam",camera:ctx.number("camera",0,20),device:el("device").value,stationary:!!ctx.placement?.confirmed,independent_preview:true});return api.status();})}]};
 }
};
// Register localization and recovery feature modules here once their backend
// contracts are stable. They can contribute actions and world-frame overlays.

export const targetSelection={
 id:"target",label:"Target",
 render({store,evidence}){
  if(store.state.pipeline_status!=="running")return {};
  const enabled=store.online&&!store.pending&&!store.state.busy;
  return {actions:[{label:"Select target",enabled,run:()=>evidence.setMode("select")},{label:"Analyze",enabled:store.online&&!store.pending,run:()=>evidence.setMode("analysis")}]};
 }
};
