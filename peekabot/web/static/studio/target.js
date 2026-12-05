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
