import {t,useLanguage} from './i18n';
export function ProcessingTimes({metrics,pages}:{metrics?:Record<string,number|null>;pages?:Record<string,number|null>}){useLanguage();
  if(!metrics)return null;
  return <details className="processing-times"><summary>{t("Processing times")}</summary><dl>{Object.entries({...metrics,...Object.fromEntries(Object.entries(pages || {}).map(([p,ms])=>[`${p}: upload to done`,ms]))}).filter(([step])=>step!=='second_reader').map(([step,ms])=><div key={step}><dt>{t(({ocr:'OCR (page work total)',identity:'Identity',masking:'Masking',extraction:'Extraction (page work total)',grounding:'Source checks',second_reader:'Second reader',send:'Intake delivery',submit_intake:'Queue intake',wait_after_process:'Wait after Process',reconciliation:'Document reconciliation'} as Record<string,string>)[step] || step)}</dt><dd>{ms==null ? t("Not measured") : ms<1000 ? t("{0} ms",{"0":ms.toFixed(0)}) : t("{0} s",{"0":(ms/1000).toFixed(2)})}</dd></div>)}</dl></details>;
}
