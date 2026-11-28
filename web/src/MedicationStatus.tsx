import {t,useLanguage} from './i18n';
import type {MedicationItem} from './types';
import {medicationStatuses} from './review';

export function MedicationStatus({item}:{item:MedicationItem}){useLanguage();
  if(item.med_status==='unknown')return null;
  return <span className={`review-status med-${item.med_status}`} aria-label={t("Medication status: {0}",{"0":t(medicationStatuses[item.med_status])})}>{t(medicationStatuses[item.med_status])}</span>;
}
