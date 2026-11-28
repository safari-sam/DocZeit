export type FieldValue = { value: string | null; state: 'stated' | 'not_stated' | 'unreadable' };
export type SourceRef = { page: number; quote: string; bbox?: number[] | null };
export type ReviewStatus = 'pending' | 'confirmed' | 'edited' | 'rejected';
export interface User {username:string; display_name:string; role:'mfa'|'physician'|'coder';can_code?:boolean; practitioner_id:string}
export interface SelectedPatient {id:string; encounter_id:string; patient_number:string; name:string; birthDate:string; case_number:string; ward:string|null}
export interface NewPatient {given_name:string; family_name:string; birth_date:string; patient_number?:string; case_number?:string; ward?:string; request_id:string}
export interface CaseSummary { intake_id?:string|null;delivery_status?:'sending'|'delivered'|'failed'|null;delivery_error?:string|null;id:string; patient:SelectedPatient; status:Case['status']; created_by:User; created_at:string; submitted_by:User|null; submitted_at:string|null; reviewed_by:User|null; review_lock_expires_at:string|null; approved_by:User|null; approved_at:string|null; transfer_ack:TransferAck|null; page_count:number; item_count:number; blocked_count:number}
export interface EditHistory { field: string; old_value: unknown; new_value: unknown; at: string; by: string }
export interface PartialDate {year:number;month?:number|null;day?:number|null}
interface ReviewItem { id: string; source: SourceRef; sources?:SourceRef[];source_line_ids?:string[];section?:string|null;date_text?:FieldValue;parsed_date?:PartialDate|null;date_kind?:'since'|'stopped'|'event'|null; confidence: number; grounded: boolean; flags: string[]; review_status: ReviewStatus; edit_history: EditHistory[]; rejection_reason: string | null }
export interface MedicationItem extends ReviewItem {
  type: 'medication'; name: FieldValue; strength: FieldValue; dose_form: FieldValue; schema: FieldValue;
  units_per_intake: FieldValue; route: FieldValue; med_status: 'new' | 'changed' | 'stopped' | 'unchanged' | 'unknown';
  table_dosage?: {when:'MORN'|'NOON'|'EVE'|'NIGHT';header:string;value:string}[] | null;
}
export interface ICDSelection {code: string | null; display: string | null; source: 'document' | 'suggested' | 'doctor_selected' | 'none'; catalogue_version: string; demo_subset?: boolean}
export interface DiagnosisItem extends ReviewItem { type: 'diagnosis'; text: FieldValue; certainty: 'G' | 'V' | 'Z' | 'A'; icd: ICDSelection; icd10gm_suggestion: {code: string; display: string} | null }
export type Item = MedicationItem | DiagnosisItem;
export interface TransferAck { transfer_id: string; received_at: string; server_time: string; created: {resourceType: string; id: string}[]; version: number; status: 'accepted' }
export interface ValidationReport { duration_ms?:number;errors: ValidationBucket; warnings: ValidationBucket; information: ValidationBucket; complete: boolean; validator: string}
interface ValidationBucket {count: number; messages: {message: string; location: string; rule: string}[]}
export type PageLabel = 'Discharge letter' | 'Medication list' | 'Lab report' | 'Other';
export interface Page { identity_notices?:Array<"name_missing"|"dob_missing"|"name_differs"|"dob_differs">; id?:string;page_no: number; filename: string; content_type: 'image/jpeg' | 'image/png' | 'application/pdf'; label: PageLabel | null; uploaded_at: string; job_status?:'queued'|'reading'|'extracting'|'done'|'failed'|'outdated';item_count?:number;ocr_confidence?:number|null;needs_retake?:boolean;identity_check?:'match'|'mismatch'|'not_found'|null;identity_display?:string|null;job_error?:string|null;upload_to_done_ms?:number|null }
export interface ProcessingState { step: 'reading' | 'extracting' | 'checking' | 'coding' | 'done' | 'error'; message: string }
export interface OcrLine { id: string; text: string; polygon: number[]; min_word_confidence: number; handwritten: boolean }
export interface OcrPage { page_no: number; width: number; height: number; unit: string; lines: OcrLine[] }
export interface Case { page_metrics?:Record<string,number|null>;final_check?:'outdated'|'checking'|'current';metrics?:Record<string,number|null>;intake_id?:string|null;delivery_status?:'sending'|'delivered'|'failed'|null;delivery_error?:string|null;delivery_attempts?:number; second_reader?:SecondReader; document_date?:string|null;document_date_text?:string|null;stay_text?:string|null; transfer_state?:'sending'|'failed'|null; transfer_error?:string|null; patient:SelectedPatient; encounter_id:string; created_by:User; submitted_by:User|null; submitted_at:string|null; reviewed_by:User|null; review_lock_expires_at:string|null; approved_by:User|null; audit_log:Record<string,unknown>[]; id: string; patient_id: string; practitioner_id: string; created_at: string; started_at: string; approved_at: string | null; pages: Page[]; items: Item[]; status: 'capturing' | 'processing' | 'review' | 'awaiting_review' | 'in_review' | 'approved' | 'transferred'; version: number; transfer_ack: TransferAck | null; flags: string[]; identity_check: 'match' | 'mismatch' | 'not_found' | null; identity_found_text: string | null; identity_confirmed: boolean; identity_confirmed_at: string | null; identity_confirmed_by: string | null; ocr_pages: OcrPage[]; section_headings: string[]; review_completed_at: string | null; processing: ProcessingState | null }
export interface ConfirmAllResult { items: Item[]; skipped_item_ids: string[]; version: number }
export interface Context { user?:User; practitioner: {id: string; name: string}; capture_practitioner?: {id: string; name: string}; patient: {id: string; name: string; birthDate: string; case_number: string; patient_number?: string; ward?: string | null; encounter_id?: string} }
export type ItemFields = Partial<Pick<MedicationItem, 'name' | 'strength' | 'dose_form' | 'schema' | 'units_per_intake' | 'route' | 'med_status' | 'flags' | 'date_text'>> & Partial<Pick<DiagnosisItem, 'text' | 'certainty' | 'icd' | 'icd10gm_suggestion'>>;

export interface ReaderFinding {id:string;page:number;item_id:string|null;kind:'disagreement'|'unverified'|'possible_missed';field:string;first:string|null;second:string|null;quote:string}
export interface SecondReader {status:'disabled'|'checking'|'complete'|'partial'|'unavailable';findings:ReaderFinding[];checked_item_ids:string[];message:string|null;completed_at:string|null;late:boolean}
