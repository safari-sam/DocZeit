import {Link, useNavigate, useParams} from 'react-router';
import {useCase} from './useCase';

export function Done() {
  const {caseId = ''} = useParams();
  const {data, error} = useCase(caseId);
  const navigate = useNavigate();
  function start() {navigate('/scan/patient');}
  if (!data) return <section className="card"><h1>Transfer receipt</h1><p role={error ? 'alert' : 'status'}>{error || 'Loading receipt...'}</p></section>;
  const ack = data.transfer_ack;
  if (data.status !== 'transferred' || !ack) return <section className="card"><h1>Transfer is not complete</h1><Link className="touch-link" to={`/capture/${caseId}/summary`}>Review &amp; transfer</Link></section>;
  const seconds = Math.max(0, Math.floor((new Date(ack.server_time || ack.received_at).getTime() - new Date(data.started_at).getTime()) / 1000));
  return <section className="card space-y-5"><p className="eyebrow">Transfer accepted</p><h1>Transferred to KIS</h1><p className="font-semibold text-lg">Captured, reviewed and transferred in {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</p><dl className="space-y-3"><div><dt>Transfer ID</dt><dd className="break-all">{ack.transfer_id}</dd></div><div><dt>Created resources</dt><dd>{ack.created.length}</dd></div><div><dt>Server time</dt><dd>{new Date(ack.server_time || ack.received_at).toLocaleString('en-GB')}</dd></div></dl><p>The KIS accepted the transaction. Temporary pages and OCR text have been removed from this capture session.</p><button onClick={start}>New case</button></section>;
}
