/** Selection uses only the exact analyzed frame, never the independent raw stream. */
export function enrollmentAt(shown,x,y){
  if(!shown||!shown.run_id||!shown.frame_token||shown.epoch==null||!Number.isFinite(x)||!Number.isFinite(y))return null;
  const hits=(shown.tracks||[]).filter(t=>{
    const b=t.bbox_xyxy;
    return t.observed===true&&t.track_id!=null&&Array.isArray(b)&&b.length===4&&b.every(Number.isFinite)&&b[0]<b[2]&&b[1]<b[3]&&x>=b[0]&&x<=b[2]&&y>=b[1]&&y<=b[3];
  }).sort((a,b)=>area(a.bbox_xyxy)-area(b.bbox_xyxy));
  return hits.length?{run_id:shown.run_id,epoch:shown.epoch,frame_token:shown.frame_token,track_id:hits[0].track_id}:null;
}
function area(b){return (b[2]-b[0])*(b[3]-b[1]);}
export function imageTarget(s){
  const p=s?.pipeline;
  if(p?.status!=="running")return "—";
  if(!p.reference_token)return "Not selected";
  if(p.frame_stale||!p.frame_token)return "Awaiting evidence";
  return p.identity?.status==="MATCH"?"Identity matched":p.identity?.status==="MISMATCH"?"Not matched":"Searching";
}

export function imagePoint(rect,w,h,x,y){
 if(!rect.width||!rect.height||!w||!h)return null;
 const k=Math.min(rect.width/w,rect.height/h),u=(x-rect.left-(rect.width-w*k)/2)/k,v=(y-rect.top-(rect.height-h*k)/2)/k;
 return u>=0&&u<=w&&v>=0&&v<=h?[u,v]:null;
}
export function soleCandidate(s){
 const p=s?.pipeline;if(p?.status!=="running"||p.frame_stale||!p.frame_token||!p.run_id||s.epoch==null)return null;
 const ts=(p.tracks||[]).filter(t=>t.observed===true);
 if(ts.length!==1)return null;const t=ts[0],b=t.bbox_xyxy;
 if(!Array.isArray(b)||b.length!==4||!b.every(Number.isFinite)||b[2]<=b[0]||b[3]<=b[1]||t.track_id==null)return null;
 return {run_id:p.run_id,epoch:s.epoch,frame_token:p.frame_token,track_id:t.track_id};
}
