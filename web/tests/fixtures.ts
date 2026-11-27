import type {FieldValue, Item, MedicationItem} from '../src/types';

const field = (value: string | null, state?: FieldValue['state']): FieldValue => ({value, state: state ?? (value === null ? 'not_stated' : 'stated')});
// Self-contained synthetic test inputs keep the web test image independent of backend files.
export function reviewItems(): Item[] {
  const base = {confidence: .98, grounded: true, flags: [] as string[], review_status: 'pending' as const, edit_history: [], rejection_reason: null};
  const meds: MedicationItem[] = [
    {id: 'med-1', name: 'Ramipril', strength: '5 mg', schema: '1-0-0', route: 'oral'},
    {id: 'med-2', name: 'Metformin', strength: '500 mg', schema: '1-0-1', route: 'oral'},
    {id: 'med-3', name: 'Atorvastatin', strength: '20 mg', schema: '0-0-1', route: null},
  ].map(m => ({...base, id: m.id, type: 'medication', source: {page: 1, quote: `${m.name} ${m.strength} ${m.schema}`}, name: field(m.name), strength: field(m.strength), dose_form: field('Tablette'), schema: field(m.schema), units_per_intake: field(null), route: field(m.route), med_status: 'unknown'}));
  meds.push({...base, id: 'med-4', type: 'medication', source: {page: 1, quote: 'Ramipr?l 5/50? mg'}, name: field(null, 'unreadable'), strength: field(null, 'unreadable'), dose_form: field(null), schema: field(null), units_per_intake: field(null), route: field(null), med_status: 'unknown', grounded: false, confidence: .3, flags: ['handwritten', 'block:unresolved']});
  return [...meds,
    {...base, id: 'dx-1', type: 'diagnosis', source: {page: 1, quote: 'Arterielle Hypertonie'}, text: field('Arterielle Hypertonie'), certainty: 'G', icd: {code: null, display: null, source: 'none', catalogue_version: '2026'}, icd10gm_suggestion: null},
    {...base, id: 'dx-2', type: 'diagnosis', source: {page: 1, quote: 'V.a. Diabetes mellitus Typ 2'}, text: field('V.a. Diabetes mellitus Typ 2'), certainty: 'V', icd: {code: null, display: null, source: 'none', catalogue_version: '2026'}, icd10gm_suggestion: null},
  ];
}
