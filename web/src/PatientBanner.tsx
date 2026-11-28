import {t,useLanguage} from './i18n';
import type {Context} from './types';
export function PatientBanner({context}: {context: Context}) {useLanguage();
  const patient = context.patient;
  return <section className="patient-banner card border-l-4 border-clinical" aria-label={t("Selected patient and practitioner")}>
    <p className="text-xs uppercase tracking-widest text-clinical">{t("Selected patient")}</p>
    <h2 className="text-xl font-semibold mt-2">{patient.name}</h2>
    <div className="flex flex-wrap gap-x-8 gap-y-2 mt-3 text-sm text-slate-600">
      <span>{t("Birth date:")} {patient.birthDate}</span><span>{t("Patient number:")} {patient.patient_number || t("Not stated")}</span><span>{t("Case number:")} {patient.case_number}</span><span>{t("Ward:")} {patient.ward || t("Not stated")}</span><span>{t("Captured by:")} {context.capture_practitioner?.name || context.practitioner.name}</span>
    </div>
  </section>;
}
