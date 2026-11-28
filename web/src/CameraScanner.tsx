import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {t,useLanguage} from './i18n';
import {Icon} from './Icon';
import {AutoCaptureGate,CAMERA_CONFIG,detectDocument,type Detection} from './cameraDetection';
import {captureVideoPage} from './cameraCapture';

interface Props{onCapture:(file:File)=>Promise<void>;onClose:()=>void;onNative:()=>void;onFinish?:()=>void;canFinish?:boolean;initialAuto?:boolean;qualityReview?:React.ReactNode;busy:boolean;failure:boolean;pageCount:number;retake:boolean;patientLabel?:string;identityWarning?:string;pageWarning?:string}
const blank:Detection={quad:null,ready:false,reason:'find',brightness:0,blur:0,fingerprint:[]};
const instructions={find:'Place the whole document inside the guide.',closer:'Move closer so the page fills the guide.',edges:'Keep all four page edges inside the camera.',align:'Use a contrasting background and align the page.',dark:'Add more light to the page.',blur:'Hold steady and let the camera focus.',ready:'Hold still. The page will be captured automatically.'};

export function CameraScanner(props:Props){
  useLanguage();
  const [auto,setAuto]=useState(props.initialAuto??true),[starting,setStarting]=useState(true),[error,setError]=useState(''),[capturing,setCapturing]=useState(false);
  const [identityChecked,setIdentityChecked]=useState(false);
  const [frame,setFrame]=useState({width:3,height:4}),[feedback,setFeedback]=useState({detection:blank,state:'searching',progress:0});
  const video=useRef<HTMLVideoElement>(null),stream=useRef<MediaStream|null>(null),alive=useRef(false),inFlight=useRef(false);
  const stopStream=useRef<()=>void>(()=>{});
  const callbacks=useRef({...props,auto,identityChecked});callbacks.current={...props,auto,identityChecked};
  useEffect(()=>setIdentityChecked(false),[props.identityWarning]);
  const gate=useRef(new AutoCaptureGate()),last=useRef<Detection>(blank),closeButton=useRef<HTMLButtonElement>(null),dialog=useRef<HTMLDivElement>(null);
  async function shutter(manual=false){
    if(inFlight.current||callbacks.current.busy||callbacks.current.failure||!video.current||!stream.current)return;
    inFlight.current=true;setCapturing(true);setError('');
    gate.current.markCaptured(performance.now(),last.current.fingerprint);
    try{
      // Manual capture preserves the full frame; an estimate from an earlier preview
      // must never crop a page the user has just moved. Auto uses this tick's ready quad.
      const file=await captureVideoPage(video.current,!manual&&last.current.ready?last.current.quad:null);
      if(manual)gate.current.markCaptured(performance.now(),last.current.fingerprint);
      await callbacks.current.onCapture(file);
    }catch{if(alive.current)setError('The page could not be captured. Please try again.');}
    finally{inFlight.current=false;if(alive.current)setCapturing(false);}
  }
  useEffect(()=>{
    alive.current=true;let disposed=false,animation=0,lastTick=0;
    const analysis=document.createElement('canvas'),ctx=analysis.getContext('2d',{willReadFrequently:true});
    const previousOverflow=document.body.style.overflow,previousFocus=document.activeElement as HTMLElement|null;
    document.body.style.overflow='hidden';closeButton.current?.focus();
    function stop(){const current=stream.current;stream.current=null;current?.getTracks().forEach(track=>{track.onended=null;track.stop();});if(video.current)video.current.srcObject=null;}
    stopStream.current=stop;
    function close(){stop();callbacks.current.onClose();}
    function hidden(){if(document.hidden)close();}
    function key(event:KeyboardEvent){
      if(event.key==='Escape'){event.preventDefault();close();}
      if(event.key==='Tab'){
        const items=dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),a[href],[tabindex="0"]');
        if(!items?.length)return;const first=items[0],last=items[items.length-1];
        if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
      }
    }
    async function open(){
      if(window.isSecureContext===false || !navigator.mediaDevices?.getUserMedia){setStarting(false);setError('Live scanning needs HTTPS and camera support. Use the phone camera instead.');return;}
      try{
        const camera=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:'environment'},width:{ideal:1920},height:{ideal:2560}}});
        if(disposed){camera.getTracks().forEach(track=>track.stop());return;}
        stream.current=camera;
        camera.getVideoTracks().forEach(track=>{track.onended=()=>{if(!disposed){stop();setError('The camera disconnected. Reopen it or use the phone camera.');}};});
        if(!video.current){stop();return;}video.current.srcObject=camera;await video.current.play();
        if(disposed){stop();return;}if(video.current.videoWidth&&video.current.videoHeight)setFrame({width:video.current.videoWidth,height:video.current.videoHeight});setStarting(false);animation=requestAnimationFrame(tick);
      }catch(exc){if(disposed)return;stop();setStarting(false);setError((exc as DOMException)?.name==='NotAllowedError'?'Camera access was denied. Allow camera access or use the phone camera.':'The camera could not start. Close other camera apps or use the phone camera.');}
    }
    function tick(now:number){
      if(disposed)return;
      const element=video.current;
      if(callbacks.current.auto && now-lastTick>=CAMERA_CONFIG.analysisIntervalMs && element && element.readyState>=2 && element.videoWidth && ctx){
        lastTick=now;
        const ratio=CAMERA_CONFIG.analysisLongEdge/Math.max(element.videoWidth,element.videoHeight),width=Math.max(1,Math.round(element.videoWidth*ratio)),height=Math.max(1,Math.round(element.videoHeight*ratio));
        if(analysis.width!==width||analysis.height!==height){analysis.width=width;analysis.height=height;setFrame({width:element.videoWidth,height:element.videoHeight});gate.current.resetStability();}
        try{
          ctx.drawImage(element,0,0,width,height);
          const detection=detectDocument(ctx.getImageData(0,0,width,height).data,width,height);last.current=detection;
          const identityPaused=!!callbacks.current.identityWarning&&!callbacks.current.identityChecked;
          const result=gate.current.update(detection,now,callbacks.current.auto&&!identityPaused,inFlight.current||callbacks.current.busy||callbacks.current.failure);
          setFeedback({detection,state:result.state,progress:result.progress});
          if(result.capture)void shutter();
        }catch{gate.current.resetStability();setError('Automatic page detection is unavailable. Use the capture button or phone camera.');}
      }
      animation=requestAnimationFrame(tick);
    }
    document.addEventListener('visibilitychange',hidden);window.addEventListener('pagehide',close);document.addEventListener('keydown',key);
    void open();
    return()=>{disposed=true;alive.current=false;cancelAnimationFrame(animation);stop();analysis.width=analysis.height=1;last.current=blank;
      document.removeEventListener('visibilitychange',hidden);window.removeEventListener('pagehide',close);document.removeEventListener('keydown',key);
      document.body.style.overflow=previousOverflow;previousFocus?.focus();};
  },[]);
  const {detection,state,progress}=feedback;
  const points=detection.quad || [{x:.12,y:.08},{x:.88,y:.08},{x:.88,y:.92},{x:.12,y:.92}];
  const identityPaused=!!props.identityWarning&&!identityChecked;
  const green=auto&&detection.ready&&progress>.65&&state!=='changePage'&&!capturing&&!props.busy&&!identityPaused;
  const status=props.failure?'A page needs attention. Review your pages before continuing.':identityPaused?'Check the patient. Auto capture is paused.':capturing||props.busy?'Saving page. You can turn to the next page.':state==='changePage'?'Turn or remove the page before the next automatic capture.':!auto?'Auto capture is off. Use the capture button.':state==='ready'?'Ready. Capturing page...':instructions[detection.reason];
  return createPortal(<div className="camera-scanner" ref={dialog} role="dialog" aria-modal="true" aria-labelledby="live-camera-title">
    <header className="live-camera-header"><div><h2 id="live-camera-title">{t(props.retake?'Retake page':'Scan pages')}</h2>{props.patientLabel && <p className="camera-patient-label" aria-label={t('Selected patient')}>{props.patientLabel}</p>}<p>{t('Pages in case: {0}',{'0':props.pageCount})}</p></div><button ref={closeButton} className="camera-close" aria-label={t('Close camera')} onClick={()=>{stopStream.current();props.onClose();}}><Icon name="close" size={24}/></button></header>
    {props.identityWarning && <div className="camera-identity-warning"><p role="alert">{props.identityWarning}</p><label><input type="checkbox" checked={identityChecked} onChange={event=>{setIdentityChecked(event.target.checked);gate.current.resetStability();}}/>{t('I checked the selected patient. Continue automatic scanning.')}</label></div>}
    {props.pageWarning && <div className="camera-page-warning"><p role="alert">{props.pageWarning}</p><button onClick={()=>{stopStream.current();props.onClose();}}>{t('Review pages')}</button></div>}
    <div className="live-camera-preview"><video ref={video} muted playsInline autoPlay aria-label={t('Live document camera')}/>
      <svg className={`camera-guide ${green?'is-ready':''}`} viewBox={`0 0 ${frame.width} ${frame.height}`} aria-label={t(green?'Page ready for capture':'Document edge guide')}>
        <polygon points={points.map(p=>`${p.x*frame.width},${p.y*frame.height}`).join(' ')} strokeWidth={Math.max(frame.width,frame.height)*.005} strokeDasharray={detection.quad?undefined:Math.max(frame.width,frame.height)*.025}/>
      </svg>
      {starting && <div className="camera-starting" role="status"><Icon name="spinner" className="icon-spin"/>{t('Starting camera...')}</div>}
    </div>
    <section className="live-camera-feedback" aria-live="polite"><p role={error||props.failure?'alert':'status'}>{t(error||status)}</p><div className="camera-stability" aria-hidden="true"><span style={{width:`${green?100:progress*100}%`}}/></div>
      {props.failure && <button className="secondary" onClick={()=>{stopStream.current();props.onClose();}}>{t('Review pages')}</button>}
      <p className="camera-local-note">{t('Page detection runs on this device. Captured pages use the existing source checks.')}</p>
    </section>
    {props.qualityReview && <div className="camera-quality-review">{props.qualityReview}</div>}<footer className="live-camera-controls"><label className="camera-auto-toggle"><input type="checkbox" checked={auto} onChange={event=>{setAuto(event.target.checked);gate.current.resetStability();}}/>{t('Auto capture')}</label>
      <button className="camera-shutter" aria-label={t('Capture page now')} disabled={starting||capturing||props.busy||props.failure||!stream.current} onClick={()=>void shutter(true)}><Icon name="camera" size={29}/></button>
      <button className="camera-finish" disabled={props.onFinish?(!props.canFinish||capturing||props.busy):false} onClick={()=>{stopStream.current();(props.onFinish??props.onClose)();}}>{t(props.onFinish?'OK, continue':'Done scanning')}</button>
    </footer><button className="camera-native" onClick={()=>{stopStream.current();props.onNative();}}>{t('Use phone camera instead')}</button>
  </div>,document.body);
}
