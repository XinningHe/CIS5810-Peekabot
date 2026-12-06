/** Operator labels and approximate capture/video boundaries; not ground truth. */
export const SCENARIOS=["distractor","short_occlusion","active_recovery","fov_exit","reversal","consecutive","viewpoint_invariance","rate_benchmark"];
export class SegmentIndex{
 constructor(){this.entries=[];this.open=null;}
 start(label,anchor){
  if(this.open||!SCENARIOS.includes(label)||!anchor?.camera_run||!Number.isFinite(anchor.capture_ns))return false;
  this.open={id:this.entries.length+1,label,start:{...anchor}};return true;
 }
 end(anchor,complete=true){
  if(!this.open)return null;
  const s=this.open;this.open=null;
  const valid=anchor?.camera_run===s.start.camera_run&&Number.isFinite(anchor.capture_ns)&&anchor.capture_ns>=s.start.capture_ns;
  const item={...s,end:valid?{...anchor}:null,complete:!!(valid&&complete)};
  this.entries.push(item);return item;
 }
}
