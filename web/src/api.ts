import type { Case, CaseSummary, ConfirmAllResult, User, SelectedPatient, NewPatient, ICDSelection, ItemFields, PageLabel, ProcessingState, ReviewStatus, TransferAck, ValidationReport } from './types';
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {...init,cache:'no-store'});
  if (!response.ok) {
    if (response.status===401) window.dispatchEvent(new Event('clinical-session-ended'));
    const body = await response.json().catch(() => null);
    const message=typeof body?.detail==='string'?body.detail:body?.detail?.message ?? JSON.stringify(body?.detail ?? `Request failed (${response.status})`);
    throw Object.assign(new Error(message),{status:response.status,validation:body?.detail?.validation});
  }
  return response.json();
}
const post = { method: 'POST' };
const pagePath = (id: string) => `/cases/${encodeURIComponent(id)}/pages`;
function uploadPage(id: string, file: File, label?: PageLabel | null, onProgress?: (percent: number) => void): Promise<Case> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `/api${pagePath(id)}`);
    xhr.timeout = 120000;
    xhr.upload.onprogress = e => { if (e.lengthComputable) onProgress?.(Math.round(e.loaded / e.total * 100)); };
    xhr.onerror = () => reject(new Error('Upload failed. Check your connection and retry.'));
    xhr.ontimeout = () => reject(new Error('Upload timed out. Check your connection and retry.'));
    xhr.onload = () => {
      if(xhr.status===401)window.dispatchEvent(new Event('clinical-session-ended'));
      try {
        const data = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else reject(new Error(typeof data.detail === 'string' ? data.detail : 'Upload failed. Please retry.'));
      } catch { reject(new Error('Upload failed. Please retry.')); }
    };
    const body = new FormData(); body.append('file', file);
    if (label) body.append('label', label);
    xhr.send(body);
  });
}
export const api = {
  createPatient: (patient:NewPatient) => request<SelectedPatient>('/patients',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(patient)}),
  patients: (q:string) => request<SelectedPatient[]>(`/patients/search?q=${encodeURIComponent(q)}`),
  cases: (view:'drafts'|'transfers') => request<CaseSummary[]>(`/cases?view=${view}`),
  queue: () => request<CaseSummary[]>('/queue'),
  submit: (id:string) => request<Case>(`/cases/${encodeURIComponent(id)}/submit`,post),
  claim: (id:string) => request<Case>(`/cases/${encodeURIComponent(id)}/review/claim`,post),
  release: (id:string) => request<Case>(`/cases/${encodeURIComponent(id)}/review/release`,post),
  searchIcd: (q: string) => request<(ICDSelection & {score: number})[]>(`/terminology/icd10gm/search?q=${encodeURIComponent(q)}`),
  validateFhir: (id: string) => request<ValidationReport>(`/cases/${encodeURIComponent(id)}/fhir/validate`, post),
  fhirDownload: (id: string) => `/api/cases/${encodeURIComponent(id)}/fhir`,
  context: () => request<User>('/context'),
  createCase: (patient_id:string, encounter_id:string) => request<Case>('/cases', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({patient_id,encounter_id})}),
  getCase: (id: string) => request<Case>(`/cases/${encodeURIComponent(id)}`),
  uploadPage,
  retryPage: (id:string,page:number)=>request<Case>(`${pagePath(id)}/${page}/retry`,post),
  deletePage: (id: string, page: number) => request<Case>(`${pagePath(id)}/${page}`, {method: 'DELETE'}),
  orderPages: (id: string, order: number[]) => request<Case>(`${pagePath(id)}/order`, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({order})}),
  labelPage: (id: string, page: number, label: PageLabel | null) => request<Case>(`${pagePath(id)}/${page}`, {method: 'PATCH', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({label})}),
  pageImage: (id: string, page: number) => `/api${pagePath(id)}/${page}/image`,
  process: (id: string) => request<Case>(`/cases/${encodeURIComponent(id)}/process`, post),
  processing: (id: string) => request<ProcessingState>(`/cases/${encodeURIComponent(id)}/processing`),
  patchItem: (id: string, itemId: string, review_status: ReviewStatus, fields?: ItemFields, editor_save = false, reason?: string, source_reviewed = false) => request<Case>(`/cases/${encodeURIComponent(id)}/items/${encodeURIComponent(itemId)}`, {method: 'PATCH', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({review_status, fields, editor_save, reason, source_reviewed})}),
  confirmIdentity: (id: string) => request<Case>(`/cases/${encodeURIComponent(id)}/identity/confirm`, post),
  confirmAll: (id: string, item_ids: string[], handwriting_reviewed = false) => request<ConfirmAllResult>(`/cases/${encodeURIComponent(id)}/confirm-all`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({item_ids,handwriting_reviewed})}),
  crop: (id: string, itemId: string) => `/api/cases/${encodeURIComponent(id)}/items/${encodeURIComponent(itemId)}/crop`,
  approve: (id: string) => request<Case>(`/cases/${encodeURIComponent(id)}/approve`, post),
  submitIntake:(id:string)=>request<{intake_id:string;delivery_status:'sending'|'delivered'|'failed'}>(`/cases/${encodeURIComponent(id)}/submit-intake`,post),
  send:(id:string)=>request<Case>(`/cases/${encodeURIComponent(id)}/send`,post),
  transfer: (id: string) => request<TransferAck>(`/cases/${encodeURIComponent(id)}/transfer`, post),
};
