import {t,useLanguage} from './i18n';
import type {Item} from './types';
import {handwritten,unclearHandwriting} from './review';
import {Icon} from './Icon';

export function HandwritingNotice({items}:{items:Item[]}){useLanguage();
  const detected=items.filter(handwritten);
  if(!detected.length)return null;
  const unclear=detected.filter(unclearHandwriting).filter(i=>i.review_status==='pending').length;
  return <aside className="handwriting-notice" role="note"><Icon name="edit"/><div><strong>{t("Handwritten notes detected in")} {detected.length} {detected.length===1 ? t("item") : t("items")}.</strong><p>{t("Please check the highlighted source before confirming.")}{unclear ? t(" {0} {1} a closer source check because the handwriting is unclear. Use OK to record your review, or Edit to correct values.",{"0":unclear,"1":unclear===1 ? t("item needs") : t("items need")}) : ""}</p></div></aside>;
}
