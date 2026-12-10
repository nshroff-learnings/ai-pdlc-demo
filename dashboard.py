"""Local dashboard; standard-library HTTP server, existing workflow and adapters."""
import json, threading, time, uuid, re, argparse
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
from run import ROOT, load, save, invoke, terraform_checks
from jsonschema import validate

RUNS = {}; LOCK = threading.RLock(); STEPS = load(ROOT/'workflow.json')['steps']
def now(): return datetime.now(timezone.utc).isoformat()
def event(run, agent, activity, status=None):
    with LOCK:
        node = run['agents'][agent]; node['activity'] = activity
        if status: node['status'] = status
        node['events'].append({'time':now(),'activity':activity,'status':node['status']})
        run['messages'].append({'role':'assistant','text':f'{agent}: {activity}'})
        save(ROOT/'runs'/run['id']/'dashboard.json',run)

def execute(run, request):
    folder=ROOT/'runs'/run['id']; artifacts={'request':{'request':request}}; agent=STEPS[0]['agent']
    try:
        save(folder/'request.json',artifacts['request'])
        for step in STEPS:
            agent=step['agent']; node=run['agents'][agent]; contracts=ROOT/'contracts'/agent
            event(run,agent,'Assembling context','running')
            envelope={'run_id':run['id'],'step':agent,'inputs':{k:artifacts[k] for k in step['inputs']},'output_contract':load(contracts/'output.json')}
            with LOCK: node.update(context=envelope,input_contract=load(contracts/'input.json'),output_contract=envelope['output_contract'])
            event(run,agent,'Validating input contract'); validate(envelope,node['input_contract']); save(folder/f'{agent}.input.json',envelope)
            event(run,agent,'Invoking Copilot' if run['mode']=='live' else 'Loading mock fixture')
            if run['mode']=='mock': time.sleep(.8)
            result=invoke(agent,envelope,run['mode']=='mock')
            with LOCK: node['output']=result
            event(run,agent,'Validating output contract'); validate(result,node['output_contract']); save(folder/f'{agent}.json',result)
            if result['status']!='completed': raise RuntimeError('Agent did not complete')
            if step['approval']:
                with LOCK: run['approval']=agent; run['decision']=None; event(run,agent,'Waiting for human approval','approval')
                while True:
                    with LOCK: decision=run['decision']
                    if decision is not None: break
                    time.sleep(.2)
                with LOCK: run['approval']=None
                if not decision: raise RuntimeError('Approval rejected')
                event(run,agent,'Human approval received','running')
            if agent=='terraform':
                event(run,agent,'Writing Terraform artifacts'); target=folder/'terraform'; target.mkdir()
                for name,content in result['files'].items():
                    if not re.fullmatch(r'[a-zA-Z0-9_-]+\.tf',name): raise ValueError('Unsafe filename')
                    (target/name).write_text(content)
            if agent=='validation':
                if not result['passed']: raise RuntimeError('Validation agent rejected implementation')
                event(run,agent,'Running Terraform CLI checks' if run['mode']=='live' else 'Terraform CLI checks skipped in mock mode')
                if run['mode']=='live': terraform_checks(folder/'terraform')
            artifacts[agent]=result; event(run,agent,'Artifacts persisted','completed')
        with LOCK: run['status']='completed'; run['messages'].append({'role':'assistant','text':'Workflow completed. Review the generated artifacts in the agent details.'})
    except Exception as exc:
        with LOCK: run['status']='failed'; run['approval']=None; run['agents'][agent]['error']=str(exc); event(run,agent,str(exc),'failed')
    finally:
        with LOCK: save(folder/'dashboard.json',run)

def start(request,mode):
    rid=uuid.uuid4().hex[:12]; (ROOT/'runs'/rid).mkdir(parents=True)
    run={'id':rid,'mode':mode,'status':'running','approval':None,'decision':None,'messages':[{'role':'user','text':request}], 'agents':{s['agent']:{'status':'pending','activity':'Waiting for dependencies','events':[]} for s in STEPS}}
    with LOCK: RUNS[rid]=run
    threading.Thread(target=execute,args=(run,request),daemon=True).start(); return rid

class Handler(BaseHTTPRequestHandler):
    def reply(self,data,status=200,kind='application/json'):
        body=json.dumps(data).encode() if kind=='application/json' else data
        self.send_response(status); self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        path=urlparse(self.path).path
        if path=='/': return self.reply((ROOT/'dashboard.html').read_bytes(),kind='text/html; charset=utf-8')
        if path=='/api/example': return self.reply(load(ROOT/'examples/request.json'))
        if path.startswith('/api/runs/'):
            with LOCK:
                run=RUNS.get(path.split('/')[-1]); return self.reply(run or {'error':'Unknown run'},200 if run else 404)
        self.reply({'error':'Not found'},404)
    def do_POST(self):
        if self.headers.get('Origin') not in (None, f'http://{self.headers.get("Host")}'): return self.reply({'error':'Invalid origin'},403)
        try:
            size=int(self.headers.get('Content-Length',0)); assert 0<size<100000
            data=json.loads(self.rfile.read(size)); path=urlparse(self.path).path
            if path=='/api/runs':
                request=data['request']; mode=data['mode']; assert isinstance(request,str) and request.strip() and mode in ('mock','live')
                return self.reply({'id':start(request,mode)},201)
            if path.startswith('/api/approve/'):
                with LOCK:
                    run=RUNS[path.split('/')[-1]]; assert run['approval']==data['agent'] and run['approval'] is not None and run['decision'] is None and isinstance(data['approve'],bool)
                    run['decision']=data['approve']
                return self.reply({'ok':True})
            return self.reply({'error':'Not found'},404)
        except Exception as exc: return self.reply({'error':str(exc) or 'Invalid request'},400)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=8765); a=p.parse_args(); print(f'Open http://127.0.0.1:{a.port}',flush=True); ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
