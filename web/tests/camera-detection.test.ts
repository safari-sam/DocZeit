import {describe,expect,it} from 'vitest';
import {AutoCaptureGate,CAMERA_CONFIG,detectDocument,project,type Detection,type Quad} from '../src/cameraDetection';
import {paddedQuad} from '../src/cameraCapture';

function scene({text=true,dark=false,clipped=false,circle=false}={}){
  const width=320,height=240,data=new Uint8ClampedArray(width*height*4);
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){
    const paper=circle?(x-160)**2+(y-120)**2<95**2:x>=(clipped?0:94)&&x<226&&y>=14&&y<226;
    const ink=text&&paper&&x>107&&x<213&&y>30&&y<213&&(y%13<2)&&x%29<24;
    const value=paper?(ink?40:dark?110:235):35;const i=(y*width+x)*4;data[i]=data[i+1]=data[i+2]=value;data[i+3]=255;
  }return{data,width,height};
}
const quad:Quad=[{x:.2,y:.1},{x:.8,y:.1},{x:.8,y:.9},{x:.2,y:.9}];
const good:Detection={quad,ready:true,reason:'ready',brightness:230,blur:300,fingerprint:[.1,.2,.3]};
const missing:Detection={...good,quad:null,ready:false,reason:'find',fingerprint:[]};

describe('local document detection',()=>{
  it('finds a readable page with four margins and returns normalized corners',()=>{
    const s=scene(),result=detectDocument(s.data,s.width,s.height);
    expect(result.ready).toBe(true);expect(result.reason).toBe('ready');expect(result.quad).not.toBeNull();
    expect(result.quad![0].x).toBeCloseTo(94/320,1);expect(result.quad![2].y).toBeCloseTo(226/240,1);
    expect(result.fingerprint).toHaveLength(192);expect(result.blur).toBeGreaterThan(CAMERA_CONFIG.minBlurVariance);
  });
  it('does not auto-capture clipped pages, dark pages, a blank sheet or round bright objects',()=>{
    for(const options of [{clipped:true},{dark:true},{text:false},{circle:true}]){
      const s=scene(options);expect(detectDocument(s.data,s.width,s.height).ready).toBe(false);
    }
    const plain=new Uint8ClampedArray(320*240*4).fill(255);expect(detectDocument(plain,320,240).quad).toBeNull();
  });
  it('retains padding and maps perspective corners without changing their order',()=>{
    const tilted:Quad=[{x:.2,y:.1},{x:.7,y:.15},{x:.85,y:.9},{x:.1,y:.8}];
    expect(project(tilted,0,0)).toEqual(tilted[0]);expect(project(tilted,1,1).x).toBeCloseTo(tilted[2].x);
    expect(project(tilted,0,1).y).toBeCloseTo(tilted[3].y);
    const expanded=paddedQuad(quad);expect(expanded[0].x).toBeLessThan(quad[0].x);expect(expanded[2].y).toBeGreaterThan(quad[2].y);
    expect(expanded.every(p=>p.x>=0&&p.x<=1&&p.y>=0&&p.y<=1)).toBe(true);
  });
});

describe('auto capture gate',()=>{
  it('requires sustained stability, respects manual mode and blocks while an upload is busy',()=>{
    const gate=new AutoCaptureGate();expect(gate.update(good,0,true,false).capture).toBe(false);
    expect(gate.update(good,CAMERA_CONFIG.stableMs-1,true,false).capture).toBe(false);
    expect(gate.update(good,1200,false,false).capture).toBe(false);
    expect(gate.update(good,1300,true,true).capture).toBe(false);
    expect(gate.update(good,1400,true,false).capture).toBe(true);
    const moved={...good,quad:quad.map(p=>({...p,x:p.x+.04})) as Quad};
    expect(gate.update(moved,1500,true,false).progress).toBe(0);
  });
  it('never repeats a static page, even after an apparent brief disappearance',()=>{
    const gate=new AutoCaptureGate();gate.markCaptured(0,good.fingerprint);
    expect(gate.update(good,3000,true,false).state).toBe('changePage');
    gate.update(missing,3100,true,false);gate.update(missing,4000,true,false);
    expect(gate.update(good,6000,true,false).capture).toBe(false);
    expect(gate.update(good,9000,true,false).state).toBe('changePage');
  });
  it('rearms only after removal and a different, stable page',()=>{
    const gate=new AutoCaptureGate(),next={...good,fingerprint:[.7,.8,.9]};gate.markCaptured(0,good.fingerprint);
    expect(gate.update(next,2000,true,false).capture).toBe(false);
    gate.update(missing,2200,true,false);gate.update(missing,3000,true,false);
    expect(gate.update(next,3200,true,false).capture).toBe(false);
    expect(gate.update(next,4500,true,false).capture).toBe(true);
    gate.markCaptured(4500,next.fingerprint);expect(gate.update(next,8000,true,false).capture).toBe(false);
  });
});
