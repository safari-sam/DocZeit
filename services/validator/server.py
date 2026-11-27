"""One official HL7 ValidationEngine/JVM, warmed once for all KIS checks."""
import sys,os,json,time,hashlib,logging
from threading import Thread,Event,Lock
from collections import OrderedDict
from pathlib import Path
sys.path.insert(0,'/workspace/backend')
from fastapi import FastAPI,HTTPException
from app.fhir.settings import get_config
from app.fhir.validation import prepare_cache,parse_outcome,report_error

app=FastAPI();ready=Event();mutex=Lock();engine=None;failure=False;failure_type=None;failure_location=[];phase='starting';cache=OrderedDict();started_at=time.perf_counter()
log=logging.getLogger('clinical.validator')

def _validate(bundle):
    import jpype
    data=json.dumps(bundle,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    Format=jpype.JClass('org.hl7.fhir.model.utilities.formats.FhirFormat')
    outcome=engine.validate(jpype.JArray(jpype.JByte)(data),Format.JSON,jpype.JClass('java.util.ArrayList')(),jpype.JClass('java.util.ArrayList')())
    parser=jpype.JClass('org.hl7.fhir.model.core.formats.JsonParser')(jpype.JClass('org.hl7.fhir.model.ModelContext').fullCoreContext())
    return parse_outcome(json.loads(str(parser.composeString(outcome))))

def warm():
    global engine,failure,failure_type,phase,failure_location
    try:
        import jpype
        config=get_config();prepare_cache(config)
        if not jpype.isJVMStarted():jpype.startJVM('-Xmx1800m','-Dfile.encoding=UTF-8',classpath=[config['validator']['jar']],convertStrings=True)
        System=jpype.JClass('java.lang.System');PrintStream=jpype.JClass('java.io.PrintStream');OutputStream=jpype.JClass('java.io.OutputStream')
        # HL7 libraries may include source values in diagnostics; never send Java output to logs.
        System.setOut(PrintStream(OutputStream.nullOutputStream()));System.setErr(PrintStream(OutputStream.nullOutputStream()))
        phase='core'
        try:
            jpype.JClass('org.slf4j.LoggerFactory').getILoggerFactory().getLogger('ROOT').setLevel(jpype.JClass('ch.qos.logback.classic.Level').OFF)
        except Exception:pass
        Builder=jpype.JClass('org.hl7.fhir.validation.ValidationEngine$ValidationEngineBuilder')
        LogInterface=jpype.JClass('org.hl7.fhir.utilities.logging.ILoggingService')
        callbacks={}
        for method in LogInterface.class_.getMethods():
            callbacks[str(method.getName())]=(lambda *args:False) if str(method.getReturnType().getName())=='boolean' else (lambda *args:None)
        java_logger=jpype.JProxy(LogInterface,dict=callbacks)
        engine=Builder().withLoggingService(java_logger).withVersion(config['fhir_version']).withNoTerminologyServer().fromSource('hl7.fhir.r4.core#'+config['fhir_version'])
        engine.setLocale(jpype.JClass('java.util.Locale').ENGLISH)
        from services.validator.references import install_fetcher
        global reference_fetcher
        reference_fetcher=install_fetcher(engine)
        phase='packages'
        for name,version in {(p['id'],p['version']) for p in config['packages'].values()}:engine.loadPackage(name,version)
        # Warm the same ISiK profiles used at finalisation with fictional fixture content.
        phase='warm_fixture'
        from pydantic import TypeAdapter
        from app.models import Item
        from app.fhir.approved import ApprovedCase
        from app.fhir.adapters.isik_r4 import build_bundle
        from datetime import datetime,timezone
        items=TypeAdapter(list[Item]).validate_python(json.loads(Path('/workspace/fixtures/sample_extraction.json').read_text(encoding='utf-8')))
        sample=ApprovedCase('validator-warmup',1,{'id':'warmup','name':'Fictional Patient','birthDate':'1958-03-14','case_number':'warmup'},{'id':'warmup','name':'Fictional Physician'},tuple(items),datetime.now(timezone.utc),b'%PDF-1.4 fictional warmup',1,confirmed_codes={})
        _validate(build_bundle(sample,config))
        phase='ready'
        ready.set();log.warning('Official validator warm-up completed in %.0f ms',(time.perf_counter()-started_at)*1000)
    except Exception as exc:
        import traceback
        failure_location=[Path(f.filename).name+':'+str(f.lineno)+':'+f.name for f in traceback.extract_tb(exc.__traceback__)]
        failure_type=type(exc).__name__+(':overload' if 'overload' in str(exc).lower() else '')
        failure=True;log.error('Official validator warm-up failed; validation remains unavailable')

@app.on_event('startup')
def startup():Thread(target=warm,daemon=True).start()

@app.get('/health')
def health():return {'ready':ready.is_set(),'failed':failure,'jvm_start_count':1 if engine is not None else 0,'phase':phase,'failure_type':failure_type,'failure_location':failure_location}

@app.post('/validate')
def validate(bundle:dict):
    if not ready.is_set():return report_error('The persistent official validator is warming up. Retry shortly.')
    if bundle.get('resourceType')!='Bundle':raise HTTPException(422,'A FHIR Bundle is required')
    if not mutex.acquire(timeout=1):return report_error('The persistent validator is busy. Retry shortly.')
    began=time.perf_counter()
    try:
        key=hashlib.sha256(json.dumps(bundle,sort_keys=True).encode()).hexdigest()
        if key in cache:result=json.loads(json.dumps(cache[key]))
        else:
            result=_validate(bundle)
            cache[key]=result
            if len(cache)>16:cache.popitem(last=False)
        result={**result,'duration_ms':round((time.perf_counter()-began)*1000,2),'warm':True}
        log.warning('FHIR validation completed in %.0f ms; errors=%d; warnings=%d',result['duration_ms'],result['errors']['count'],result['warnings']['count'])
        return result
    except Exception:return report_error('The persistent official validator could not complete this check. No clinical data was logged.')
    finally:mutex.release()
