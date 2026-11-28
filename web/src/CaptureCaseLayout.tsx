import {t,useLanguage} from './i18n';
import {useEffect, useState} from 'react';
import {Link, Outlet, useParams} from 'react-router';
import {useAuth} from './Auth';
import {api} from './api';
import {PatientBanner} from './PatientBanner';
import type {Context} from './types';

export function CaptureCaseLayout() {useLanguage();
  const {caseId = ''} = useParams();
  const {user} = useAuth();
  const [context, setContext] = useState<Context>();
  const [error, setError] = useState('');
  useEffect(() => {
    if (!user) return;
    let active = true;
    setContext(undefined); setError('');
    api.getCase(caseId).then(data => {
      if (active) setContext({user, practitioner: {id: user.practitioner_id, name: user.display_name}, capture_practitioner: {id: data.created_by.practitioner_id, name: data.created_by.display_name}, patient: data.patient});
    }).catch(e => {if (active) setError((e as Error).message);});
    return () => {active = false;};
    // Activity responses replace the session object; they must not remount an open editor.
  }, [caseId, user?.username, user?.role]);
  if (error) return <section className="card"><h1>{t("Case unavailable")}</h1><p role="alert">{t(error)}</p><Link className="touch-link" to="/home">{t("Back to home")}</Link></section>;
  if (!context) return <p role="status">{t("Loading selected patient...")}</p>;
  return <div className="case-content space-y-5"><PatientBanner context={context}/><Outlet context={context}/></div>;
}
