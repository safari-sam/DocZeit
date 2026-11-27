"""Real TCP streamable-HTTP MCP exchange with the official server and client SDK."""
import os,sys,socket,subprocess,time
from pathlib import Path
from app.mcp_terminology import batch


def test_read_only_catalogue_tools_through_real_mcp_client(monkeypatch):
    root=Path(__file__).resolve().parents[2]
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'MCP_HOST':'127.0.0.1','MCP_PORT':str(port),'CLINICAL_DATA_ROOT':str(root)}
    process=subprocess.Popen([sys.executable,str(root/'services/terminology-mcp/server.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        ready=False
        for _ in range(100):
            try:
                with socket.create_connection(('127.0.0.1',port),timeout=.1):ready=True;break
            except OSError:time.sleep(.05)
        assert ready,'MCP server did not start'
        monkeypatch.setenv('TERMINOLOGY_MCP_URL',f'http://127.0.0.1:{port}/mcp')
        results=batch([('catalogue_info',{}),('search_icd10gm',{'text':'Hypertonie','limit':2}),('get_icd10gm',{'code':'E11.90'}),('validate_icd10gm',{'code':'E11.90'}),('lookup_atc',{'substance_or_brand':'Ramipril'}),('validate_atc',{'code':'C09AA05'})])
        assert results[0]['icd10gm']['version']=='2026'
        assert 0<len(results[1])<=2
        assert results[2]['code']=='E11.90' and results[3]['valid']
        assert results[4][0]['code']=='C09AA05' and results[5]['valid']
    finally:
        process.terminate();process.wait(timeout=10)
