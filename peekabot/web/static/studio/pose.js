/** Screen-to-ground placement and camera gizmo in the imported Z-up scene. */
export function groundAt(rect,clientX,clientY,center,dist,b){
 if(!rect.width||!rect.height)return null;
 const x=2*(clientX-rect.left)/rect.width-1,y=1-2*(clientY-rect.top)/rect.height,t=Math.tan(Math.PI/8);
 const eye=center.map((v,i)=>v+dist*b.back[i]),ray=b.back.map((v,i)=>-v+b.right[i]*x*t*rect.width/rect.height+b.up[i]*y*t);
 if(ray[2]>=-1e-6)return null;
 const k=-eye[2]/ray[2];return k>0?[eye[0]+k*ray[0],eye[1]+k*ray[1]]:null;
}
export function inMap(xy,bounds){
 return Array.isArray(xy)&&xy.length===2&&xy.every(Number.isFinite)&&Array.isArray(bounds)&&bounds.length===2&&xy.every((v,i)=>v>=bounds[0][i]&&v<bounds[1][i]);
}
export function handlePoint(p){const a=p.yaw_deg*Math.PI/180;return [p.x+.65*Math.cos(a),p.y+.65*Math.sin(a)];}
export function headingAt(p,xy){return Math.atan2(xy[1]-p.y,xy[0]-p.x)*180/Math.PI;}
export function cameraGizmo(p){
 const a=p.yaw_deg*Math.PI/180,b=p.pitch_deg*Math.PI/180,f=p.hfov_deg*Math.PI/180;
 const base=[p.x,p.y,.025],center=[p.x,p.y,p.height],front=[Math.cos(a)*Math.cos(b),Math.sin(a)*Math.cos(b),-Math.sin(b)],right=[Math.sin(a),-Math.cos(a),0],down=[-Math.cos(a)*Math.sin(b),-Math.sin(a)*Math.sin(b),-Math.cos(b)];
 const pos=[],rgb=[];const line=(u,v,c=[.78,.85,.91])=>{pos.push(...u,...v);rgb.push(...c,...c);};
 const h=handlePoint(p);line(base,center);line(base,[...h,.025]);for(const sign of [-1,1])line([...h,.025],[h[0]-.16*Math.cos(a+sign*.6),h[1]-.16*Math.sin(a+sign*.6),.025]);
 for(let i=0;i<24;i++){const q=i*Math.PI/12,r=(i+1)*Math.PI/12;line([p.x+.12*Math.cos(q),p.y+.12*Math.sin(q),.025],[p.x+.12*Math.cos(r),p.y+.12*Math.sin(r),.025]);}
 const depth=.6,w=depth*Math.tan(f/2),height=w*.65,cs=[];
 for(const [sx,sy] of [[-1,-1],[1,-1],[1,1],[-1,1]]){const q=center.map((v,i)=>v+depth*front[i]+sx*w*right[i]+sy*height*down[i]);cs.push(q);line(center,q);}
 for(let i=0;i<4;i++)line(cs[i],cs[(i+1)%4]);
 return {positions:new Float32Array(pos),colors:new Float32Array(rgb)};
}
export function solidMesh(g){
 const empty=()=>({positions:new Float32Array(),colors:new Float32Array()});
 if(!g||g.schema!=="peekabot-display-voxels/1"||!Array.isArray(g.origin)||g.origin.length!==3||!g.origin.every(Number.isFinite)||!Number.isFinite(g.resolution)||g.resolution<=0||!Array.isArray(g.cells)||g.cells.length>2500||!g.cells.every(c=>Array.isArray(c)&&c.length===3&&c.every(x=>Number.isSafeInteger(x)&&x>=0&&x<=10000)))return empty();
 const keys=new Set(g.cells.map(c=>c.join(","))),p=[],rgb=[];
 const faces=[
 [[-1,0,0],[[0,0,0],[0,0,1],[0,1,1],[0,1,0]],.32],
 [[1,0,0],[[1,0,0],[1,1,0],[1,1,1],[1,0,1]],.44],
 [[0,-1,0],[[0,0,0],[1,0,0],[1,0,1],[0,0,1]],.38],
 [[0,1,0],[[0,1,0],[0,1,1],[1,1,1],[1,1,0]],.48],
 [[0,0,-1],[[0,0,0],[0,1,0],[1,1,0],[1,0,0]],.28],
 [[0,0,1],[[0,0,1],[1,0,1],[1,1,1],[0,1,1]],.62]];
 for(const c of g.cells)for(const [n,verts,shade] of faces){if(keys.has(c.map((v,i)=>v+n[i]).join(",")))continue;for(const k of [0,1,2,0,2,3]){p.push(...c.map((v,i)=>g.origin[i]+(v+verts[k][i])*g.resolution));rgb.push(shade*.9,shade*.95,shade);}}
 return {positions:new Float32Array(p),colors:new Float32Array(rgb)};
}

/** Atlas clearance grid, exact cell extent. Merge only adjacent equal-state
 * cells along each row; no resampling or classification in the browser. */
export function validPlanningGrid(g,mapId){
 return !!(g?.schema==="atlas-planning-grid/1"&&g.map_id===mapId&&typeof g.grid_id==="string"&&g.grid_id.length===64&&Array.isArray(g.origin)&&g.origin.length===3&&g.origin.every(Number.isFinite)&&Number.isFinite(g.resolution)&&g.resolution>0&&Array.isArray(g.shape)&&g.shape.length===2&&g.shape.every(n=>Number.isSafeInteger(n)&&n>0)&&g.shape[0]*g.shape[1]<=250000&&Array.isArray(g.rows)&&g.rows.length===g.shape[0]&&g.rows.every(r=>typeof r==="string"&&r.length===g.shape[1]&&/^[0-3]+$/.test(r)));
}
export function gridCellAt(g,xy){
 if(!g||!xy)return null;const ix=Math.floor((xy[0]-g.origin[0])/g.resolution),iy=Math.floor((xy[1]-g.origin[1])/g.resolution);
 return ix>=0&&iy>=0&&ix<g.shape[0]&&iy<g.shape[1]?Number(g.rows[ix][iy]):null;
}
export function planningMesh(g,mapId){
 const positions=[],colors=[];
 if(validPlanningGrid(g,mapId)){
  const palette=[[.125,.145,.16],[.285,.305,.32],[.47,.42,.34],[.57,.63,.62]],r=g.resolution,o=g.origin;
  for(let i=0;i<g.shape[0];i++){const row=g.rows[i];for(let j=0;j<row.length;){let end=j+1;while(end<row.length&&row[end]===row[j])end++;
   const x=o[0]+i*r,x2=x+r,y=o[1]+j*r,y2=o[1]+end*r,z=.005;
   positions.push(x,y,z,x2,y,z,x2,y2,z,x,y,z,x2,y2,z,x,y2,z);
   for(let k=0;k<6;k++)colors.push(...palette[Number(row[j])]);j=end;
  }}
 }
 return {positions:new Float32Array(positions),colors:new Float32Array(colors)};
}
export function voxelOutline(hit){
 if(!hit||hit.kind!=="mapped_occlusion_hypothesis"||![hit.lower,hit.upper].every(v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite)))return null;
 const lo=hit.lower,hi=hit.upper,p=[],colors=[],col=[.93,.66,.34];
 if(!lo.every((v,i)=>hi[i]>v))return null;
 const line=(a,b)=>{p.push(...a,...b);colors.push(...col,...col);};
 for(const z of [lo[2],hi[2],.035]){const q=[[lo[0],lo[1],z],[hi[0],lo[1],z],[hi[0],hi[1],z],[lo[0],hi[1],z]];for(let i=0;i<4;i++)line(q[i],q[(i+1)%4]);}
 for(const x of [lo[0],hi[0]])for(const y of [lo[1],hi[1]])line([x,y,lo[2]],[x,y,hi[2]]);
 return {positions:new Float32Array(p),colors:new Float32Array(colors)};
}

export function validOccupancySurface(g,grid){
 return !!(g?.schema==="atlas-occupied-surface/1"&&grid&&g.map_id===grid.map_id&&g.grid_id===grid.grid_id&&g.resolution===grid.resolution&&Array.isArray(g.origin)&&g.origin.length===3&&g.origin.every((v,i)=>v===grid.origin[i])&&Array.isArray(g.shape)&&g.shape.length===3&&g.shape.every(n=>Number.isSafeInteger(n)&&n>0)&&g.shape[0]===grid.shape[0]&&g.shape[1]===grid.shape[1]&&g.cutaway&&g.full);
}
export function occupiedSurfaceMesh(g,grid,variant="cutaway"){
 const p=[],c=[],empty=()=>({positions:new Float32Array(),colors:new Float32Array()});
 if(!validOccupancySurface(g,grid))return empty();
 const rects=g[variant]?.rects;
 if(!Array.isArray(rects)||rects.length>100000)return empty();
 for(const face of rects){
  if(!Array.isArray(face)||face.length!==6||!face.every(Number.isSafeInteger))return empty();
  const [axis,sign,plane,u,v0,v1]=face;
  if(axis<0||axis>2||![-1,1].includes(sign))return empty();
  const [a,b]=[0,1,2].filter(i=>i!==axis);
  if(plane<0||plane>g.shape[axis]||u<0||u>=g.shape[a]||v0<0||v1<=v0||v1>g.shape[b])return empty();
  const shade=axis===2?(sign===1?.66:.34):axis===0?.47:.54;
  for(const [du,v] of [[0,v0],[1,v0],[1,v1],[0,v0],[1,v1],[0,v1]]){const xyz=[0,0,0];xyz[axis]=plane;xyz[a]=u+du;xyz[b]=v;p.push(...xyz.map((n,i)=>g.origin[i]+g.resolution*n));c.push(shade*.93,shade*.97,shade);}
 }
 return {positions:new Float32Array(p),colors:new Float32Array(c)};
}
