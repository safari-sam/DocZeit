/** Local-only page detection. Conservative thresholds; manual capture is always available. */
export const CAMERA_CONFIG={analysisLongEdge:360,analysisIntervalMs:200,minPageArea:.22,maxPageArea:.92,
  minPaperContrast:22,minBrightness:135,minBlurVariance:45,minEdgeContrast:10,minEdgeSupport:.6,
  frameMargin:.025,minRectangularity:.78,stableMs:1100,maxCornerMovement:.012,
  pageAwayMs:650,captureCooldownMs:1600,minContentDifference:.045,cropPadding:.035};
export interface Point{x:number;y:number}
export type Quad=[Point,Point,Point,Point]; // clockwise: top left, top right, bottom right, bottom left
export interface Detection{quad:Quad|null;ready:boolean;reason:'find'|'closer'|'edges'|'align'|'dark'|'blur'|'ready';brightness:number;blur:number;fingerprint:number[]}
const distance=(a:Point,b:Point)=>Math.hypot(a.x-b.x,a.y-b.y);
export function quadArea(q:Quad){return Math.abs(q.reduce((n,p,i)=>n+p.x*q[(i+1)%4].y-p.y*q[(i+1)%4].x,0))/2;}

/** Map normalized output coordinates into a perspective quadrilateral. */
export function project(q:Quad,u:number,v:number):Point{
  const [a,b,c,d]=q,dx1=b.x-c.x,dx2=d.x-c.x,dy1=b.y-c.y,dy2=d.y-c.y;
  const dx3=a.x-b.x+c.x-d.x,dy3=a.y-b.y+c.y-d.y,den=dx1*dy2-dx2*dy1;
  const g=Math.abs(den)>1e-9?(dx3*dy2-dx2*dy3)/den:0,h=Math.abs(den)>1e-9?(dx1*dy3-dx3*dy1)/den:0;
  const w=g*u+h*v+1;
  return {x:((b.x-a.x+g*b.x)*u+(d.x-a.x+h*d.x)*v+a.x)/w,
    y:((b.y-a.y+g*b.y)*u+(d.y-a.y+h*d.y)*v+a.y)/w};
}

export function detectDocument(data:Uint8ClampedArray,width:number,height:number):Detection{
  const empty=(reason:Detection['reason']='find'):Detection=>({quad:null,ready:false,reason,brightness:0,blur:0,fingerprint:[]});
  if(width<30 || height<30 || data.length<width*height*4)return empty();
  const size=width*height,gray=new Float32Array(size),integral=new Float64Array((width+1)*(height+1));
  for(let y=0;y<height;y++){let row=0;for(let x=0;x<width;x++){const i=y*width+x;gray[i]=.299*data[4*i]+.587*data[4*i+1]+.114*data[4*i+2];row+=gray[i];integral[(y+1)*(width+1)+x+1]=integral[y*(width+1)+x+1]+row;}}
  const smooth=new Float32Array(size),samples:number[]=[];
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){
    const x0=Math.max(0,x-2),x1=Math.min(width,x+3),y0=Math.max(0,y-2),y1=Math.min(height,y+3),stride=width+1;
    const value=(integral[y1*stride+x1]-integral[y0*stride+x1]-integral[y1*stride+x0]+integral[y0*stride+x0])/((x1-x0)*(y1-y0));
    smooth[y*width+x]=value;if((x+y*width)%7===0)samples.push(value);
  }
  samples.sort((a,b)=>a-b);const low=samples[Math.floor(samples.length*.1)],high=samples[Math.floor(samples.length*.92)];
  if(high<CAMERA_CONFIG.minBrightness)return empty('dark');
  if(high-low<CAMERA_CONFIG.minPaperContrast)return empty();
  const threshold=Math.max(125,high-Math.max(12,(high-low)*.18));
  const seen=new Uint8Array(size),queue=new Int32Array(size);let best:number[]=[];
  for(let seed=0;seed<size;seed++){
    if(seen[seed] || smooth[seed]<threshold)continue;
    let head=0,tail=1;queue[0]=seed;seen[seed]=1;const component:number[]=[];
    while(head<tail){const i=queue[head++];component.push(i);const x=i%width,y=Math.floor(i/width);
      if(x>0&&!seen[i-1]&&smooth[i-1]>=threshold){seen[i-1]=1;queue[tail++]=i-1;}
      if(x<width-1&&!seen[i+1]&&smooth[i+1]>=threshold){seen[i+1]=1;queue[tail++]=i+1;}
      if(y>0&&!seen[i-width]&&smooth[i-width]>=threshold){seen[i-width]=1;queue[tail++]=i-width;}
      if(y<height-1&&!seen[i+width]&&smooth[i+width]>=threshold){seen[i+width]=1;queue[tail++]=i+width;}}
    if(component.length>best.length)best=component;
  }
  if(best.length<size*.05)return empty();
  let tl=best[0],tr=tl,br=tl,bl=tl;
  const xy=(i:number)=>({x:i%width,y:Math.floor(i/width)});
  let minSum=Infinity,maxSum=-Infinity,minDiff=Infinity,maxDiff=-Infinity;
  for(const i of best){const x=i%width,y=Math.floor(i/width),sum=x+y,diff=x-y;
    if(sum<minSum){minSum=sum;tl=i;}if(sum>maxSum){maxSum=sum;br=i;}if(diff>maxDiff){maxDiff=diff;tr=i;}if(diff<minDiff){minDiff=diff;bl=i;}}
  const q=[tl,tr,br,bl].map(i=>{const p=xy(i);return{x:p.x/(width-1),y:p.y/(height-1)};}) as Quad;
  const area=quadArea(q);if(area<CAMERA_CONFIG.minPageArea)return empty('closer');
  if(area*size/best.length<CAMERA_CONFIG.minRectangularity)return empty();
  const top=distance(q[0],q[1]),bottom=distance(q[3],q[2]),left=distance(q[0],q[3]),right=distance(q[1],q[2]);
  const pixels=(a:Point,b:Point)=>Math.hypot((a.x-b.x)*width,(a.y-b.y)*height);
  const pixelWidth=(pixels(q[0],q[1])+pixels(q[3],q[2]))/2,pixelHeight=(pixels(q[0],q[3])+pixels(q[1],q[2]))/2,ratio=Math.max(pixelWidth,pixelHeight)/Math.max(1,Math.min(pixelWidth,pixelHeight));
  const center={x:q.reduce((s,p)=>s+p.x,0)/4,y:q.reduce((s,p)=>s+p.y,0)/4};
  const sample=(x:number,y:number)=>gray[Math.max(0,Math.min(height-1,Math.round(y*(height-1))))*width+Math.max(0,Math.min(width-1,Math.round(x*(width-1))))];
  const fingerprint:number[]=[];let brightness=0;
  // Normalize the interior into coarse ink-density tiles, not a saved image.
  for(let ty=0;ty<16;ty++)for(let tx=0;tx<12;tx++){
    let ink=0;
    for(let sy=0;sy<3;sy++)for(let sx=0;sx<3;sx++){
      const p=project(q,.06+.88*(tx+(sx+.5)/3)/12,.06+.88*(ty+(sy+.5)/3)/16),value=sample(p.x,p.y);
      brightness+=value;ink+=Math.max(0,Math.min(1,(high-value)/150));
    }fingerprint.push(ink/9);
  }
  brightness/=fingerprint.length*9;
  let sum=0,squares=0,count=0;
  const inner=q.map(p=>({x:p.x+(center.x-p.x)*.13,y:p.y+(center.y-p.y)*.13}));
  for(let y=2;y<height-2;y++)for(let x=2;x<width-2;x++){
    const nx=x/(width-1),ny=y/(height-1);let inside=true;
    for(let n=0;n<4;n++){const a=inner[n],b=inner[(n+1)%4];if((b.x-a.x)*(ny-a.y)-(b.y-a.y)*(nx-a.x)<0){inside=false;break;}}
    if(!inside)continue;
    const i=y*width+x;
    const value=4*gray[i]-gray[i-1]-gray[i+1]-gray[i-width]-gray[i+width];sum+=value;squares+=value*value;count++;}
  const blur=count?squares/count-(sum/count)**2:0;
  const result=(reason:Detection['reason']):Detection=>({quad:q,ready:reason==='ready',reason,brightness,blur,fingerprint});
  if(area>CAMERA_CONFIG.maxPageArea || q.some(p=>p.x<CAMERA_CONFIG.frameMargin||p.y<CAMERA_CONFIG.frameMargin||p.x>1-CAMERA_CONFIG.frameMargin||p.y>1-CAMERA_CONFIG.frameMargin))return result('edges');
  if(ratio<1.15||ratio>2.2||Math.min(top,bottom)/Math.max(top,bottom)<.55||Math.min(left,right)/Math.max(left,right)<.55||Math.abs(center.x-.5)>.25||Math.abs(center.y-.5)>.25)return result('align');
  for(let side=0;side<4;side++){
    const a=q[side],b=q[(side+1)%4];let supported=0,contrast=0;
    for(let n=1;n<20;n++){const f=n/20,x=a.x+(b.x-a.x)*f,y=a.y+(b.y-a.y)*f;
      const inward={x:x+(center.x-x)*.055,y:y+(center.y-y)*.055},outward={x:x-(center.x-x)*.075,y:y-(center.y-y)*.075};
      const difference=sample(inward.x,inward.y)-sample(outward.x,outward.y);contrast+=difference;if(difference>5)supported++;}
    if(contrast/19<CAMERA_CONFIG.minEdgeContrast||supported/19<CAMERA_CONFIG.minEdgeSupport)return result('align');
  }
  if(brightness<CAMERA_CONFIG.minBrightness)return result('dark');
  if(blur<CAMERA_CONFIG.minBlurVariance)return result('blur');
  return result('ready');
}

export class AutoCaptureGate{
  private anchor:Quad|null=null;private stableSince:number|null=null;private awaySince:number|null=null;
  private lastCapture=-Infinity;private lastFingerprint:number[]|null=null;private waiting=false;private sawAway=false;
  markCaptured(now:number,fingerprint:number[]){this.lastCapture=now;this.lastFingerprint=[...fingerprint];this.waiting=true;this.sawAway=false;this.awaySince=null;this.anchor=null;this.stableSince=null;}
  resetStability(){this.anchor=null;this.stableSince=null;}
  update(d:Detection,now:number,enabled:boolean,busy:boolean):{capture:boolean;progress:number;state:'searching'|'hold'|'ready'|'changePage'|'busy'}{
    if(!d.quad){this.resetStability();if(this.waiting){this.awaySince??=now;if(now-this.awaySince>=CAMERA_CONFIG.pageAwayMs)this.sawAway=true;}return{capture:false,progress:0,state:this.waiting?'changePage':'searching'};}
    this.awaySince=null;
    const different=!this.lastFingerprint?.length || d.fingerprint.length!==this.lastFingerprint.length || d.fingerprint.reduce((s,v,i)=>s+Math.abs(v-this.lastFingerprint![i]),0)/d.fingerprint.length>=CAMERA_CONFIG.minContentDifference;
    if(this.waiting && (!this.sawAway||!different)){this.resetStability();return{capture:false,progress:0,state:'changePage'};}
    if(!d.ready){this.resetStability();return{capture:false,progress:0,state:'searching'};}
    if(!this.anchor||d.quad.some((p,i)=>distance(p,this.anchor![i])>CAMERA_CONFIG.maxCornerMovement)){this.anchor=d.quad.map(p=>({...p})) as Quad;this.stableSince=now;}
    const progress=Math.min(1,(now-(this.stableSince??now))/CAMERA_CONFIG.stableMs);
    if(busy)return{capture:false,progress,state:'busy'};
    const ready=progress>=1 && now-this.lastCapture>=CAMERA_CONFIG.captureCooldownMs;
    return{capture:ready&&enabled,progress,state:ready?'ready':'hold'};
  }
}
