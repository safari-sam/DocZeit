export interface Practitioner {id: string; name: string}
export interface HospitalPatient {id: string; name: string; birth_date: string | null; patient_number: string | null; case_numbers: string[]; counts?: Record<string, number>}
export interface ImportSource {confirmed_by: string | null; captured_by?: string | null; approved_by?: string | null; confirmed_at: string | null; received_at?: string | null; transfer_id: string | null; document_id: string | null; page: number | null; quote: string | null; imported: boolean}
export interface HospitalImport {id: string; transfer_id: string; confirmed_by: string | null; captured_by?: string | null; approved_by?: string | null; confirmed_at: string | null; received_at?: string | null; document_id: string | null; resource_count: number; counts: Record<string, number>; targets: string[]}
export interface HospitalMedication {id: string; resource_type: 'MedicationStatement'; name: string | null; strength: string | null; schema: string | null; timing: {when: string; value: number; unit: string | null}[]; route: string | null; status: string; atc: string | null; source: ImportSource}
export interface HospitalCondition {id: string; resource_type: 'Condition'; text: string | null; code: string | null; display: string | null; certainty: string | null; source: ImportSource}
export interface HospitalDocument {id: string; resource_type: 'DocumentReference'; title: string | null; date: string | null; status: string; source: ImportSource}
export type HospitalRow = HospitalMedication | HospitalCondition | HospitalDocument;
export class WorkstationError extends Error {constructor(message: string, public status: number) {super(message);}}
async function request<T>(path: string, method = 'GET'): Promise<T> {
  const response = await fetch(`/api/workstation${path}`, {method, credentials:'same-origin', cache:'no-store'});
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new WorkstationError(typeof data?.detail === 'string' ? data.detail : `Request failed (${response.status})`,response.status);
  }
  return response.json();
}
const patientPath = (id: string) => `/patients/${encodeURIComponent(id)}`;
export const workstationApi = {
  loginDetails: () => request<{practitioner: Practitioner}>('/login'),
  login: () => request<{practitioner: Practitioner}>('/login','POST'),
  logout: () => request('/logout','POST'),
  session: () => request<{practitioner: Practitioner}>('/session'),
  patients: (q = '', birth_date = '', patient_number = '') => request<HospitalPatient[]>(`/patients?${new URLSearchParams({q,birth_date,patient_number})}`),
  patient: (id: string) => request<HospitalPatient>(patientPath(id)),
  medications: (id: string) => request<HospitalMedication[]>(`${patientPath(id)}/medications`),
  conditions: (id: string) => request<HospitalCondition[]>(`${patientPath(id)}/conditions`),
  documents: (id: string) => request<HospitalDocument[]>(`${patientPath(id)}/documents`),
  imports: (id: string) => request<HospitalImport[]>(`${patientPath(id)}/imports`),
  documentUrl: (id: string, page?: number | null) => `/api/workstation/documents/${encodeURIComponent(id)}/content${page ? `#page=${page}` : ''}`,
  raw: (row: Pick<HospitalRow,'resource_type'|'id'>) => request<Record<string,unknown>>(`/resources/${encodeURIComponent(row.resource_type)}/${encodeURIComponent(row.id)}`),
  bundleUrl: (pid: string, id: string) => `/api/workstation${patientPath(pid)}/imports/${encodeURIComponent(id)}/bundle`,
};
