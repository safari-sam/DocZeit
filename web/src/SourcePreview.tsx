import {t,useLanguage} from './i18n';
import {useEffect, useRef, useState} from 'react';
import {useOutletContext} from 'react-router';
import {createPortal} from 'react-dom';
import {TransformComponent, TransformWrapper} from 'react-zoom-pan-pinch';
import {api} from './api';
import {PatientBanner} from './PatientBanner';
import {Icon} from './Icon';
import type {Context, Item} from './types';

export function SourcePreview({caseId, item, large = false, compact = false}: {caseId: string; item: Item; large?: boolean; compact?: boolean}) {useLanguage();
  const [failed, setFailed] = useState(false), [open, setOpen] = useState(false);
  const [selected,setSelected]=useState(item.source);
  const extras=item.sources?.filter(s=>s.page!==item.source.page || s.quote!==item.source.quote).map((s,n)=><button className="review-action" key={n} onClick={()=>{setSelected(s);setOpen(true);}}><Icon name="source"/>{t("Source page")} {s.page}</button>);
  if(compact)return <><button className="review-action" onClick={()=>{setSelected(item.source);setOpen(true);}}><Icon name="source"/>{t("Source")}</button>{extras}{open && <PageViewer caseId={caseId} item={{source:selected}} onClose={()=>setOpen(false)}/>}</>;
  return <div className="space-y-3"><button className="source-button" onClick={() => {setSelected(item.source);setOpen(true);}} aria-label={t("View full source page {0}",{"0":item.source.page})}>
    {failed ? <span className="block py-5">{t("Source preview unavailable. Open full page.")}</span> : <img className={`w-full object-contain ${large ? "max-h-96" : "max-h-52"}`} src={api.crop(caseId, item.id)} alt={t("Source crop from page {0}",{"0":item.source.page})} loading="lazy" onError={() => setFailed(true)}/>}
  </button>{!item.source.bbox && <p className="text-xs text-slate-500">{t("Full page preview; no source box is available.")}</p>}{large && <button className="secondary" onClick={() => {setSelected(item.source);setOpen(true);}}>{t("View full page")}</button>}
  {extras}{open && <PageViewer caseId={caseId} item={{source:selected}} onClose={() => setOpen(false)}/>}</div>;
}

export function PageSource({caseId,page,quote}:{caseId:string;page:number;quote:string}){useLanguage();
  const [open,setOpen]=useState(false);
  return <><button className="review-action" onClick={()=>setOpen(true)}><Icon name="source"/>{t("Source page")} {page}</button>{open && <PageViewer caseId={caseId} item={{source:{page,quote}}} onClose={()=>setOpen(false)}/>}</>;
}

export function ItemSourceDialog({caseId,item,onClose}:{caseId:string;item:Item;onClose:()=>void}){useLanguage();
  const [source,setSource]=useState(item.source);
  const primary=source.page===item.source.page&&source.quote===item.source.quote&&JSON.stringify(source.bbox)===JSON.stringify(item.source.bbox);
  const actions=(item.sources?.length || 0)>1?<nav className="flex flex-wrap gap-2" aria-label={t('Sources')}>{item.sources!.map((ref,n)=><button className="secondary" key={n} onClick={()=>setSource(ref)}>{t('Source page')} {ref.page}</button>)}</nav>:undefined;
  return <PageViewer key={JSON.stringify(source)} caseId={caseId} item={{source}} onClose={onClose} cropItemId={primary?item.id:undefined} extraActions={actions}/>;
}

function PageViewer({caseId, item, onClose,cropItemId,extraActions}: {caseId: string; item: Pick<Item,'source'>; onClose: () => void;cropItemId?:string;extraActions?:React.ReactNode}) {useLanguage();
  const context = useOutletContext<Context>();
  const [failed, setFailed] = useState(false), [size, setSize] = useState<{width: number; height: number}>();
  const [full,setFull]=useState(!cropItemId);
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
  const bbox = full?item.source.bbox:undefined;
  return createPortal(<div className="fixed inset-0 z-50 bg-slate-950/70 p-2 sm:p-5 flex items-center justify-center source-overlay"><div ref={dialog} role="dialog" aria-modal="true" aria-labelledby="page-viewer-title" className="bg-white rounded-xl w-full max-w-6xl max-h-full overflow-y-auto p-4 space-y-4"><div className="flex justify-between items-center gap-3"><h2 id="page-viewer-title" className="font-semibold text-xl">{t("Source page")} {item.source.page}</h2><button ref={close} className="secondary" onClick={onClose}>{t("Close")}</button></div><p className="text-xs text-slate-500">{context.patient.name} · {context.patient.case_number}</p><blockquote className="source-quote">{item.source.quote}</blockquote>{extraActions}{cropItemId && <button className="secondary" onClick={()=>{setFull(value=>!value);setFailed(false);setSize(undefined);}}>{t(full?'Source crop':'View full page')}</button>}<p className="text-sm text-slate-600">{t("Pinch to zoom. Drag to pan.")} {!full?t("Source crop. Open the full page to see the highlighted location."):bbox ? t("The highlighted box marks the source location.") : t("No exact highlight is available for this hint. Check the full source page.")}</p>
    {failed ? <p role="alert">{t("This source page is unavailable. It may have been deleted after transfer.")}</p> : <TransformWrapper minScale={.5} maxScale={8} initialScale={1} centerOnInit>
      {({zoomIn, zoomOut, resetTransform}) => <><div className="flex flex-wrap gap-2"><button className="secondary" onClick={() => zoomIn()}>{t("Zoom in")}</button><button className="secondary" onClick={() => zoomOut()}>{t("Zoom out")}</button><button className="secondary" onClick={() => resetTransform()}>{t("Reset view")}</button></div><TransformComponent wrapperStyle={{width: '100%', height: '60vh', background: '#e2e8f0', touchAction: 'none'}}><div className="relative" style={{width: size?.width ?? 600, height: size?.height ?? 800}}><img draggable={false} className="block w-full h-full" src={full?api.pageImage(caseId,item.source.page):api.crop(caseId,cropItemId!)} alt={t(full?"Full source page {0}":"Source crop from page {0}",{"0":item.source.page})} onError={() => setFailed(true)} onLoad={e => {const ratio = e.currentTarget.naturalWidth / e.currentTarget.naturalHeight; const height = Math.min(window.innerHeight * .6, 900); const width = Math.min(window.innerWidth - 60, 1000, height * ratio); setSize({width, height: width / ratio});}}/>{bbox && <div aria-label={t("Highlighted source area")} className="absolute border-2 border-red-600 bg-yellow-300/20 pointer-events-none" style={{left: `${bbox[0] * 100}%`, top: `${bbox[1] * 100}%`, width: `${(bbox[2] - bbox[0]) * 100}%`, height: `${(bbox[3] - bbox[1]) * 100}%`}}/>}</div></TransformComponent></>}
    </TransformWrapper>}
  </div></div>, document.body);
}
