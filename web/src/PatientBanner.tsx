import type {Context} from './types';
export function PatientBanner({context}: {context: Context}) {
  const patient = context.patient;
  return <section className="patient-banner card border-l-4 border-clinical" aria-label="Selected patient and practitioner">
    <p className="text-xs uppercase tracking-widest text-clinical">Selected patient</p>
    <h2 className="text-xl font-semibold mt-2">{patient.name}</h2>
    <div className="flex flex-wrap gap-x-8 gap-y-2 mt-3 text-sm text-slate-600">
      <span>Birth date: {patient.birthDate}</span><span>Patient number: {patient.patient_number || 'Not stated'}</span><span>Case number: {patient.case_number}</span><span>Ward: {patient.ward || 'Not stated'}</span><span>Captured by: {context.capture_practitioner?.name || context.practitioner.name}</span>
    </div>
  </section>;
}
