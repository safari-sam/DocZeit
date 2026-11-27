export function ProcessingTimes({metrics}:{metrics?:Record<string,number|null>}){
  if(!metrics)return null;
  return <details className="processing-times"><summary>Processing times</summary><dl>{Object.entries(metrics).map(([step,ms])=><div key={step}><dt>{({ocr:'OCR',identity:'Identity',masking:'Masking',extraction:'Extraction',grounding:'Source checks',second_reader:'Second reader',send:'Intake delivery',submit_intake:'Queue intake'} as Record<string,string>)[step] || step}</dt><dd>{ms==null?'Not measured':ms<1000?`${ms.toFixed(0)} ms`:`${(ms/1000).toFixed(2)} s`}</dd></div>)}</dl></details>;
}
