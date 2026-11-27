import type {MedicationItem} from './types';
import {medicationStatuses} from './review';

export function MedicationStatus({item}:{item:MedicationItem}){
  if(item.med_status==='unknown')return null;
  return <span className={`review-status med-${item.med_status}`} aria-label={`Medication status: ${medicationStatuses[item.med_status]}`}>{medicationStatuses[item.med_status]}</span>;
}
