import {useEffect, useRef, useState} from 'react';
import {useOutletContext} from 'react-router';
import {createPortal} from 'react-dom';
import {TransformComponent, TransformWrapper} from 'react-zoom-pan-pinch';
import {api} from './api';
import {PatientBanner} from './PatientBanner';
import {Icon} from './Icon';
import type {Context, Item} from './types';

export function SourcePreview({caseId, item, large = false, compact = false}: {caseId: string; item: Item; large?: boolean; compact?: boolean}) {
  const [failed, setFailed] = useState(false), [open, setOpen] = useState(false);
  if(compact)return <><button className="review-action" onClick={()=>setOpen(true)}><Icon name="source"/>Source</button>{open && <PageViewer caseId={caseId} item={item} onClose={()=>setOpen(false)}/>}</>;
  return <div className="space-y-3"><button className="source-button" onClick={() => setOpen(true)} aria-label={`View full source page ${item.source.page}`}>
    {failed ? <span className="block py-5">Source preview unavailable. Open full page.</span> : <img className={`w-full object-contain ${large ? 'max-h-96' : 'max-h-52'}`} src={api.crop(caseId, item.id)} alt={`Source crop from page ${item.source.page}`} loading="lazy" onError={() => setFailed(true)}/>}
  </button>{!item.source.bbox && <p className="text-xs text-slate-500">Full page preview; no source box is available.</p>}{large && <button className="secondary" onClick={() => setOpen(true)}>View full page</button>}
  {open && <PageViewer caseId={caseId} item={item} onClose={() => setOpen(false)}/>}</div>;
}

export function PageSource({caseId,page,quote}:{caseId:string;page:number;quote:string}){
  const [open,setOpen]=useState(false);
  return <><button className="review-action" onClick={()=>setOpen(true)}><Icon name="source"/>Source page {page}</button>{open && <PageViewer caseId={caseId} item={{source:{page,quote}}} onClose={()=>setOpen(false)}/>}</>;
}

function PageViewer({caseId, item, onClose}: {caseId: string; item: Pick<Item,'source'>; onClose: () => void}) {
  const context = useOutletContext<Context>();
  const [failed, setFailed] = useState(false), [size, setSize] = useState<{width: number; height: number}>();
  const dialog = useRef<HTMLDivElement>(null), close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden'; close.current?.focus();
    function key(e: KeyboardEvent) {
      if (e.key === 'Escape') {e.preventDefault(); onClose();}
      if (e.key === 'Tab') {
        const controls = dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled),[href],input,[tabindex="0"]');
        if (!controls?.length) return;
        const first = controls[0], last = controls[controls.length - 1];
        if (e.shiftKey && document.activeElement === first) {e.preventDefault(); last.focus();}
        else if (!e.shiftKey && document.activeElement === last) {e.preventDefault(); first.focus();}
      }
    }
    document.addEventListener('keydown', key);
    return () => {document.body.style.overflow = overflow; document.removeEventListener('keydown', key); previous?.focus();};
  }, [onClose]);
  const bbox = item.source.bbox;
  return createPortal(<div className="fixed inset-0 z-50 bg-slate-950/70 p-2 sm:p-5 flex items-center justify-center source-overlay"><div ref={dialog} role="dialog" aria-modal="true" aria-labelledby="page-viewer-title" className="bg-white rounded-xl w-full max-w-6xl max-h-full overflow-y-auto p-4 space-y-4"><div className="flex justify-between items-center gap-3"><h2 id="page-viewer-title" className="font-semibold text-xl">Source page {item.source.page}</h2><button ref={close} className="secondary" onClick={onClose}>Close</button></div><p className="text-xs text-slate-500">{context.patient.name} · {context.patient.case_number}</p><blockquote className="source-quote">{item.source.quote}</blockquote><p className="text-sm text-slate-600">Pinch to zoom. Drag to pan. {bbox?'The highlighted box marks the source location.':'No exact highlight is available for this hint. Check the full source page.'}</p>
    {failed ? <p role="alert">This source page is unavailable. It may have been deleted after transfer.</p> : <TransformWrapper minScale={.5} maxScale={8} initialScale={1} centerOnInit>
      {({zoomIn, zoomOut, resetTransform}) => <><div className="flex flex-wrap gap-2"><button className="secondary" onClick={() => zoomIn()}>Zoom in</button><button className="secondary" onClick={() => zoomOut()}>Zoom out</button><button className="secondary" onClick={() => resetTransform()}>Reset view</button></div><TransformComponent wrapperStyle={{width: '100%', height: '60vh', background: '#e2e8f0', touchAction: 'none'}}><div className="relative" style={{width: size?.width ?? 600, height: size?.height ?? 800}}><img draggable={false} className="block w-full h-full" src={api.pageImage(caseId, item.source.page)} alt={`Full source page ${item.source.page}`} onError={() => setFailed(true)} onLoad={e => {const ratio = e.currentTarget.naturalWidth / e.currentTarget.naturalHeight; const height = Math.min(window.innerHeight * .6, 900); const width = Math.min(window.innerWidth - 60, 1000, height * ratio); setSize({width, height: width / ratio});}}/>{bbox && <div aria-label="Highlighted source area" className="absolute border-2 border-red-600 bg-yellow-300/20 pointer-events-none" style={{left: `${bbox[0] * 100}%`, top: `${bbox[1] * 100}%`, width: `${(bbox[2] - bbox[0]) * 100}%`, height: `${(bbox[3] - bbox[1]) * 100}%`}}/>}</div></TransformComponent></>}
    </TransformWrapper>}
  </div></div>, document.body);
}
