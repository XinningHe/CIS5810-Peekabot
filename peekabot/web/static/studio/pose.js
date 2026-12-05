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
