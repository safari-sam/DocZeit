import type {Case, FieldValue, Item} from './types';

export const medicationFields = ['name', 'strength', 'dose_form', 'schema', 'units_per_intake', 'route'] as const;
export const fieldLabels: Record<string, string> = {name: 'Name', strength: 'Strength', dose_form: 'Dose form', schema: 'Schema', units_per_intake: 'Units per intake time', route: 'Route', text: 'Text', med_status: 'Medication status', certainty: 'Certainty', icd: 'ICD-10-GM selection', icd10gm_suggestion: 'ICD code'};
export const medicationStatuses = {new: 'New', changed: 'Changed', stopped: 'Stopped', unchanged: 'Unchanged', unknown: 'Unknown'};
export const certaintyLabels = {G: 'Confirmed G', V: 'Suspected V', Z: 'History Z', A: 'Excluded A'};
export const fieldText = (field: FieldValue) => field.state === 'not_stated' || (field.state === 'stated' && !field.value) ? 'Not stated' : field.state === 'unreadable' ? 'Unreadable' : field.value!;
export const blocked = (item: Item) => item.review_status !== 'rejected' && item.flags.some(flag => flag.startsWith('block:'));
export const needsDecision = (item: Item) => item.review_status === 'pending' || blocked(item);
export const identityMismatch = (c: Case) => !c.identity_confirmed && (c.identity_check === 'mismatch' || c.flags.includes('block:identity_mismatch'));
export const identityResolved = (c: Case) => c.identity_check === 'match' || c.identity_confirmed;
export const reviewComplete = (c: Case) => identityResolved(c) && !c.items.some(needsDecision) && !c.flags.some(f => f.startsWith('block:'));

export function schemaHelper(field: FieldValue) {
  if (field.state !== 'stated' || !field.value) return null;
  const parts = field.value.split('-').map(s => s.trim());
  if ((parts.length !== 3 && parts.length !== 4) || parts.some(p => !/^(?:\d+(?:[.,]\d+)?|[½¼¾]|\d+\/\d+)$/.test(p))) return null;
  if (parts.length === 3) parts.push('0');
  return ['Morning', 'Noon', 'Evening', 'Night'].map((label, i) => `${label} ${parts[i]}`).join(' · ');
}

export function originalCertaintyMarker(item: Item) {
  return item.type === 'diagnosis' ? item.source.quote.match(/V\.\s*a\.|Verdacht(?:\s+auf)?|Z\.\s*n\.|Zustand\s+nach|ausgeschlossen|Ausschluss|\bDD\b/i)?.[0] : null;
}

export function statedCode(item: Item, c: Case) {
  if (item.type !== 'diagnosis') return null;
  if (item.icd) return item.icd.code ? item.icd : null;
  if (!item.icd10gm_suggestion) return null;
  const code = item.icd10gm_suggestion.code;
  const source = [item.source.quote, ...c.ocr_pages.filter(p => p.page_no === item.source.page).flatMap(p => p.lines.map(l => l.text))].join('\n');
  return source.includes(code) ? {...item.icd10gm_suggestion, source: 'document', demo_subset: false} : null;
}

export function flagLabel(flag: string) {
  const labels: Record<string, string> = {
    handwritten: 'Handwritten - check source',
    'block:handwritten_unclear': 'Unclear handwriting - edit from the source or exclude this item',
    'warn:handwritten_check_source': 'Handwritten - check source',
    'warn:handwritten_reviewed': 'Handwritten source checked by a physician',
    'block:handwritten_needs_manual_review': 'Handwritten - editor Save or Reject required',
    'block:quote_not_found': 'Quote not found in source - check manually',
    'block:unresolved': 'Unclear source - editor Save or Reject required',
    'block:multiple_source_pages': 'Source spans multiple pages - reject and re-capture',
    'block:marker_not_in_quote': 'Status or certainty marker not found in quote',
    'warn:non_standard_schema': 'Non-standard schema',
    'warn:low_ocr_confidence': 'Low scan quality',
    'warn:paused': 'Paused medication',
    'warn:differential': 'Differential diagnosis',
  };
  if (flag.startsWith('warn:value_not_in_quote:')) return `Value not found in quote: ${fieldLabels[flag.split(':')[2]] ?? 'clinical field'}`;
  return labels[flag] ?? (flag.startsWith('block:') ? 'Manual decision required' : 'Check source manually');
}


export const reviewValue = (field: FieldValue) => field.value?.trim() ? field.value : field.state === 'unreadable' ? 'Unreadable' : 'Not stated';
export function medicationSchedule(item: import('./types').MedicationItem) {
  if (item.schema.value) return item.schema.value;
  if (item.table_dosage?.length) return item.table_dosage.map(d => `${({MORN:'Morning',NOON:'Noon',EVE:'Evening',NIGHT:'Night'})[d.when]} ${d.value}`).join(' / ');
  return 'Schedule not stated';
}

export const handwritten = (item:Item) => item.flags.includes('handwritten');
export const unclearHandwriting = (item:Item) => handwritten(item) && (item.flags.includes('block:handwritten_unclear') || item.flags.includes('block:handwritten_needs_manual_review') || Object.values(item).some(v=>v && typeof v==='object' && 'state' in v && v.state==='unreadable'));
