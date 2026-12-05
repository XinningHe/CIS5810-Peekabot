/** Read-only adapter for the stabilized, server-validated world-belief contract.
 * Never infer a metric pose, a forecast, or a path from display geometry.
 */
export function recoveryView(s,cloud,online){
  if(!online)return {pose:"—",target:null,recovery:"—",layers:[]};
  const b=s.belief;
  const estimated=cloud?.demo===true&&cloud?.metric===false&&s.pose?.pose_kind==="operator_assumed_stationary";
  const pose=!!(s.pose_current&&s.pose?.map_id&&(cloud?.metric===true||estimated)&&s.pose.map_id===cloud.map_id);
  const result={pose:pose?(estimated?"Assumed":"Validated"):"Unlocalized",target:null,recovery:cloud&&!pose?"Needs pose":"—",layers:[]};
  if(!pose||s.pipeline_status!=="running"||!s.busy||s.stage!=="track"||b?.schema!=="atlas-belief/1"||b.mode!=="live"||b.map_id!==cloud.map_id||(estimated&&(!b.estimated_demo||b.camera_pose_kind!=="operator_assumed_stationary")))return result;
  if(!["OBSERVED","PREDICTED"].includes(b.status)||!b.belief){result.target="Unknown";result.recovery="No current belief";return result;}
  result.target=b.status==="OBSERVED"?"Observed":b.prediction_phase==="search_only"?"Uncertain search":"Predicted";
  result.recovery=b.status==="OBSERVED"?"Tracking":b.simulated_robot?.state==="moving"?"Simulating":b.candidates?.length?"Candidate available":"Searching";
  const finiteXY=v=>Array.isArray(v)&&v.length>=2&&Number.isFinite(v[0])&&Number.isFinite(v[1]);
  // Lines are on the scene ground plane; demo overlays are estimates, not validated measurements.
  const layer=(id,pts,col)=>{
    const p=[],c=[];
    if(!Array.isArray(pts)||pts.length>512||!pts.every(finiteXY))return;
    for(let i=1;i<pts.length;i++){p.push(pts[i-1][0],pts[i-1][1],.02,pts[i][0],pts[i][1],.02);c.push(...col,...col);}
    if(p.length)result.layers.push({id,positions:new Float32Array(p),colors:new Float32Array(c)});
  };
  layer("observed-trail",(b.observed_filter_trail||[]).map(p=>p.xy),[.88,.9,.91]);
  if(finiteXY(b.belief.mean)){const [x,y]=b.belief.mean;layer("target-marker",[[x-.09,y],[x+.09,y],[x,y],[x,y-.09],[x,y+.09]],b.status==="OBSERVED"?[.88,.9,.91]:[.83,.70,.49]);}
  if(b.status==="PREDICTED"){
    const v=b.belief,m=v.mean,r=v.ellipse95_m,a=v.angle_rad;
    if(finiteXY(m)&&finiteXY(r)&&r[0]>=0&&r[1]>=0&&Number.isFinite(a)){
      const pts=Array.from({length:65},(_,i)=>{const t=i*Math.PI/32,x=r[0]*Math.cos(t),y=r[1]*Math.sin(t);return [m[0]+x*Math.cos(a)-y*Math.sin(a),m[1]+x*Math.sin(a)+y*Math.cos(a)];});
      layer("uncertainty",pts,[.83,.70,.49]);
    }
    if(b.prediction_phase==="short_term")layer("forecast",(b.predicted_trajectory||[]).map(p=>p.xy),[.83,.70,.49]);
    if(b.simulated_robot?.state==="moving")layer("simulated-path",b.simulated_robot.path_xy,[.55,.64,.71]);
    else if(b.candidates?.[0]?.score>0)layer("candidate-path",b.candidates[0].path_xy,[.55,.64,.71]);
  }
  return result;
}
export function renderRecovery(scene,view){
  const ids=["observed-trail","target-marker","uncertainty","forecast","simulated-path","candidate-path"];
  for(const id of ids){const l=view.layers.find(x=>x.id===id);if(l)scene.setLayer(id,l);else scene.removeLayer(id);}
}
