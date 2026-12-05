/** Render server-provided observations and forecasts; never extrapolate in the browser. */
export function motionLayers(d,height,stamp){
 const layers=[],finite=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite);
 if(d?.schema!=="atlas-motion-diagnostics/1")return {layers,detail:""};
 const white=[.90,.94,.96], violet=[.69,.66,1], mint=[.40,.80,.69], gray=[.64,.70,.74], amber=[.94,.73,.37];
 function lines(id,segments,color,z=.09){
   const positions=[],colors=[];
   for(const pair of segments){if(!Array.isArray(pair)||pair.length!==2)continue;
     const a=pair[0],b=pair[1];if(![a,b].every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)))continue;
     positions.push(...a,...b);colors.push(...color,...color);}
   if(positions.length)layers.push({id,positions:new Float32Array(positions),colors:new Float32Array(colors)});
 }
 const xyz=(p,z=.09)=>[...p,z];
 const chain=(points,z=.09)=>points.slice(1).map((p,i)=>[xyz(points[i],z),xyz(p,z)]);
 function ring(p,r,z=.09,n=24){
   const pts=Array.from({length:n+1},(_,i)=>[p[0]+r*Math.cos(i*2*Math.PI/n),p[1]+r*Math.sin(i*2*Math.PI/n),z]);
   return pts.slice(1).map((v,i)=>[pts[i],v]);
 }
 const trails=(d.trail_segments||[]).slice(-8).flatMap(segment=>Array.isArray(segment)&&segment.length<=160?chain(segment.map(p=>p.xy).filter(finite),.065):[]);
 lines("motion-trail",trails,gray);
 if(!d.observed||!finite(d.position_xy))return {layers,detail:""};
 const p=d.position_xy,H=Number.isFinite(height)&&height>=1.2&&height<=2.3?height:1.75;
 // A height-scaled locator, not reconstructed anatomy or gait.
 lines("person-locator",[...ring(p,.13,.10),[xyz(p,.10),xyz(p,H-.12)],...ring(p,.085,H-.08),...ring(p,.07,H-.08,12)],white);
 if(finite(d.measurement_xy)){
   const q=d.measurement_xy;
   lines("motion-measurement",[[xyz([q[0]-.06,q[1]],.13),xyz([q[0]+.06,q[1]],.13)],[xyz([q[0],q[1]-.06],.13),xyz([q[0],q[1]+.06],.13)]],mint);
 }
 const predictions=(d.forecasts||[]).filter(f=>finite(f.xy)&&Number.isFinite(f.horizon_s)).slice(0,3);
 const way=[p,...predictions.map(f=>f.xy)];
 const dashed=[];
 for(let i=1;i<way.length;i++){
   const a=way[i-1],b=way[i],dist=Math.hypot(b[0]-a[0],b[1]-a[1]),n=Math.min(60,Math.max(1,Math.ceil(dist/.10)));
   for(let j=0;j<n;j+=2){
     const interp=t=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,.12];
     dashed.push([interp(j/n),interp(Math.min(1,(j+1)/n))]);
   }
 }
 lines("motion-forecast",[...dashed,...predictions.flatMap(f=>ring(f.xy,.06,.12,16))],violet);
 const last=d.latest_comparison;
 if(last&&finite(last.xy)&&finite(last.observation_xy)&&Number.isFinite(last.observation_ns)&&stamp>=last.observation_ns&&stamp-last.observation_ns<=500000000){
   lines("forecast-error",[[xyz(last.xy,.16),xyz(last.observation_xy,.16)],...ring(last.xy,.045,.16,12)],amber);
 }
 const metric=d.metrics?.["1.0"];
 const fmt=v=>Number.isFinite(v)?v.toFixed(2):"—";
 let detail="Speed "+fmt(d.speed_m_s)+" m/s"+(metric?" · 1s forecast residual "+fmt(metric.mean_error_m)+" m ("+metric.samples+" samples)":" · collecting 1s forecast comparisons");
 if(metric?.later_samples>=10)detail+=" · First 10: "+fmt(metric.first_mean_error_m)+" m / recent: "+fmt(metric.later_mean_error_m)+" m";
 if(Number.isFinite(metric?.stationary_mean_error_m))detail+=" · No-motion baseline "+fmt(metric.stationary_mean_error_m)+" m";
 return {layers,detail};
}
