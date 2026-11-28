import {CAMERA_CONFIG,project,type Point,type Quad} from './cameraDetection';
import {IMAGE_CONFIG} from './imageProcessing';

function drawTriangle(ctx:CanvasRenderingContext2D,source:HTMLCanvasElement,s:Point[],d:Point[]){
  const sx1=s[1].x-s[0].x,sy1=s[1].y-s[0].y,sx2=s[2].x-s[0].x,sy2=s[2].y-s[0].y;
  const dx1=d[1].x-d[0].x,dy1=d[1].y-d[0].y,dx2=d[2].x-d[0].x,dy2=d[2].y-d[0].y,den=sx1*sy2-sx2*sy1;
  if(Math.abs(den)<1e-7)return;
  const a=(dx1*sy2-dx2*sy1)/den,c=(dx2*sx1-dx1*sx2)/den,b=(dy1*sy2-dy2*sy1)/den,e=(dy2*sx1-dy1*sx2)/den;
  ctx.save();ctx.beginPath();ctx.moveTo(d[0].x,d[0].y);ctx.lineTo(d[1].x,d[1].y);ctx.lineTo(d[2].x,d[2].y);ctx.closePath();ctx.clip();
  ctx.setTransform(a,b,c,e,d[0].x-a*s[0].x-c*s[0].y,d[0].y-b*s[0].x-e*s[0].y);ctx.drawImage(source,0,0);ctx.restore();
}

export function paddedQuad(q:Quad):Quad{
  const center={x:q.reduce((s,p)=>s+p.x,0)/4,y:q.reduce((s,p)=>s+p.y,0)/4};
  return q.map(p=>({x:Math.max(0,Math.min(1,p.x+(p.x-center.x)*CAMERA_CONFIG.cropPadding)),y:Math.max(0,Math.min(1,p.y+(p.y-center.y)*CAMERA_CONFIG.cropPadding))})) as Quad;
}

/** Canonical uploaded image and its OCR share the same corrected coordinate system. */
export async function captureVideoPage(video:HTMLVideoElement,quad:Quad|null):Promise<File>{
  if(!video.videoWidth||!video.videoHeight)throw new Error('The camera is not ready yet.');
  const frame=document.createElement('canvas');frame.width=video.videoWidth;frame.height=video.videoHeight;
  const input=frame.getContext('2d');if(!input)throw new Error('Camera capture is unavailable in this browser.');
  input.drawImage(video,0,0);
  let output=frame;
  try{
    if(quad){
      const q=paddedQuad(quad).map(p=>({x:p.x*frame.width,y:p.y*frame.height})) as Quad;
      const distance=(a:Point,b:Point)=>Math.hypot(a.x-b.x,a.y-b.y);
      const width=Math.max(distance(q[0],q[1]),distance(q[3],q[2])),height=Math.max(distance(q[0],q[3]),distance(q[1],q[2]));
      const scale=Math.min(1,IMAGE_CONFIG.maxLongEdge/Math.max(width,height));
      output=document.createElement('canvas');output.width=Math.max(1,Math.round(width*scale));output.height=Math.max(1,Math.round(height*scale));
      const ctx=output.getContext('2d');if(!ctx)throw new Error('Camera capture is unavailable in this browser.');
      ctx.fillStyle='white';ctx.fillRect(0,0,output.width,output.height);ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality='high';
      // Small affine triangles approximate the projective map without a WASM download
      // or a full-resolution JavaScript pixel loop on the phone.
      const cols=12,rows=16;
      for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){
        const uv=[[x/cols,y/rows],[(x+1)/cols,y/rows],[(x+1)/cols,(y+1)/rows],[x/cols,(y+1)/rows]];
        const s=uv.map(([u,v])=>project(q,u,v)),d=uv.map(([u,v])=>({x:u*output.width,y:v*output.height}));
        drawTriangle(ctx,frame,[s[0],s[1],s[2]],[d[0],d[1],d[2]]);drawTriangle(ctx,frame,[s[0],s[2],s[3]],[d[0],d[2],d[3]]);
      }
    }
    // Lossless intermediate: existing prepareImage performs the single JPEG encode
    // and the same blur/darkness checks as native-camera uploads.
    const blob=await new Promise<Blob>((resolve,reject)=>output.toBlob(b=>b?resolve(b):reject(new Error('The page could not be captured. Please try again.')),'image/png'));
    return new File([blob],'camera-page.png',{type:'image/png'});
  }finally{frame.width=frame.height=1;if(output!==frame)output.width=output.height=1;}
}
