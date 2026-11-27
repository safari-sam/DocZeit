import type {Item} from './types';
import {handwritten,unclearHandwriting} from './review';
import {Icon} from './Icon';

export function HandwritingNotice({items}:{items:Item[]}){
  const detected=items.filter(handwritten);
  if(!detected.length)return null;
  const unclear=detected.filter(unclearHandwriting).filter(i=>i.review_status==='pending').length;
  return <aside className="handwriting-notice" role="note"><Icon name="edit"/><div><strong>Handwritten notes detected in {detected.length} {detected.length===1?'item':'items'}.</strong><p>Please check the highlighted source before confirming.{unclear?` ${unclear} ${unclear===1?'item needs':'items need'} Edit or Exclude because the handwriting is unclear.`:''}</p></div></aside>;
}
