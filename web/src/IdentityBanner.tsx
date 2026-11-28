import {t,useLanguage,locale} from './i18n';
import {useState} from 'react';
import {Link, useOutletContext} from 'react-router';
import {identityMismatch, identityResolved} from './review';
import type {Case, Context} from './types';
import {api} from './api';

export function IdentityBanner({data, onUpdate}: {data: Case; onUpdate?: (c: Case) => void}) {useLanguage();
  const context = useOutletContext<Context>();
  const [checked, setChecked] = useState(false);
  const canReview = context.user ? context.user.role === 'physician' && data.status === 'in_review' && data.reviewed_by?.username === context.user.username : data.status === 'review';
  if (identityResolved(data)) return <section className="identity-green" role="status"><h2 className="font-semibold">{data.identity_check === 'match' ? t("Patient identity matches") : t("Patient identity confirmed by practitioner")}</h2><p>{data.identity_check === 'match' ? t("The name and birth date agree with the selected patient.") : t("Confirmed {0}.",{"0":new Date(data.identity_confirmed_at!).toLocaleString(locale())})}</p></section>;
  return <IdentityNotFound data={data} context={context} onUpdate={onUpdate} canReview={canReview} checked={checked} setChecked={setChecked}/>;
}

function IdentityNotFound({data, context, onUpdate, canReview, checked, setChecked}: {data: Case; context: Context; onUpdate?: (c: Case) => void; canReview: boolean; checked: boolean; setChecked: (checked: boolean) => void}) {useLanguage();
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  async function confirm() {if (!onUpdate) return; setBusy(true); setError(''); try {onUpdate(await api.confirmIdentity(data.id));} catch(e) {setError((e as Error).message);} finally {setBusy(false);}}
  return <section className="identity-yellow"><h2 className="font-semibold">{identityMismatch(data) ? t("Check patient details") : t("Patient identity not found")}</h2><p>{identityMismatch(data) ? t("The document details differ from the stored patient record. Check the mismatch below. Continuing uses the stored patient record for this capture and transfer; document details will not overwrite it.") : t("Confirm the document belongs to the selected patient before using Confirm all.")}</p>{data.identity_found_text && <blockquote className="source-quote">{data.identity_found_text}</blockquote>}<p><strong>{t("Stored patient:")}</strong> {data.patient.name}, {data.patient.birthDate}</p><Link className="touch-link" to="/scan/patient">{t("Change selected patient")}</Link><label className="flex items-start gap-3 py-3"><input type="checkbox" className="mt-1" checked={checked} onChange={e => setChecked(e.target.checked)} disabled={busy || !canReview}/><span>{identityMismatch(data) ? t("I have checked the mismatch. Continue using the stored record for") : t("I confirm this document belongs to")} {data.patient.name}, {data.patient.birthDate}</span></label><button disabled={!checked || busy || !onUpdate || !canReview} onClick={() => void confirm()}>{busy ? t("Confirming...") : identityMismatch(data) ? t("Continue with stored patient") : t("Confirm patient identity")}</button>{error && <p role="alert">{t(error)}</p>}</section>;
}
