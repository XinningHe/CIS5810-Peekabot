/** Feature modules contribute to the same page and never replace its viewports. */
export const reconstruct={
  id:"reconstruct",label:"Reconstruction",
  render(ctx){
    const {store,el,allow,act}=ctx,s=store.state,d=s.completed||[];
    const imported=d.includes("import_scene"),captured=d.includes("scan"),built=d.includes("reconstruct"),live=ctx.mode==="live",actions=[];
    if(imported)return {actions:[{label:"Import scene",enabled:allow.sceneImport,run:ctx.chooseScene}],steps:[["Imported scene",true,false]],notes:["Estimated geometry; no surveyed metric validation."]};
    actions.push({label:"Import scene",primary:!captured&&!s.busy&&!live,enabled:allow.sceneImport,run:ctx.chooseScene});
    if(!captured)actions.push({label:"Import video",primary:false,enabled:allow.import,run:ctx.choose},{label:"Scan webcam",enabled:allow.scan,run:()=>ctx.confirmCapture("webcam")});
    actions.push({label:built?"Reconstruct again":"Reconstruct",primary:captured&&!built&&!s.busy&&!live,enabled:allow.reconstruct,run:()=>act({task:"reconstruct",device:el("device").value,max_views:el("budget").value===""?null:Number(el("budget").value),rerun:store.state.completed?.includes("reconstruct")===true})});
    if(built)actions.push({label:"Refresh preview",enabled:allow.refresh,run:()=>act({task:"refresh_preview"})});
    if(s.busy)actions.push({label:"Stop job",stop:true,enabled:allow.stop,run:()=>act({task:"stop"})});
    return {actions,steps:[["Capture",captured,!captured&&!live],["Reconstruct",built,captured&&!built&&!live]]};
  }
};
export const observe={
  id:"observe",label:"Live camera",
  render(ctx){
    const {store,el,api}=ctx,s=store.state,occupied=["starting","running","stopping"].includes(s.pipeline_status);
    const actions=occupied?[{label:"Stop camera",stop:true,enabled:store.online&&!store.pending&&s.pipeline_status!=="stopping",run:()=>store.run(async()=>{const p=await api.state();if(!p.pipeline?.run_id)throw Error("No active camera");await api.pipeline("stop",{epoch:p.epoch,run_id:p.pipeline.run_id});return api.status();})}]:[{label:"Start camera",primary:s.completed?.some(stage=>["reconstruct","import_scene"].includes(stage))===true,enabled:store.online&&!store.pending&&!s.busy,run:()=>store.run(async()=>{const p=await api.state();await api.pipeline("start",{epoch:p.epoch,source:"webcam",camera:ctx.number("camera",0,20),device:el("device").value,stationary:false,independent_preview:true});return api.status();})}];
    return {actions,steps:[["Live camera",false,occupied]],notes:occupied?["Raw camera and analyzed frame are separate evidence streams. World localization is not integrated."]:[]};
  }
};
export const recover={id:"recover",label:"Recovery",render(ctx){return {notes:ctx.store.state.completed?.includes("import_scene")?["Operator-confirmed pose, 3D tracking and viewpoint recovery are pending integration."]:ctx.store.state.completed?.includes("reconstruct")?["World localization, 3D tracking and viewpoint recovery are pending integration."]:[]};}};
