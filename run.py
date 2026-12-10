import argparse, json, pathlib, subprocess, shutil, uuid, re
from jsonschema import validate
ROOT = pathlib.Path(__file__).resolve().parent

def load(path):
    return json.loads(path.read_text())

def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")

def invoke(agent, envelope, mock):
    if mock:
        return load(ROOT / 'fixtures' / f'{agent}.json')
    # Only a structured execution message; instructions live in the agent.
    result = subprocess.run(['copilot', '--agent', agent, '--prompt', json.dumps(envelope), '--silent'], cwd=ROOT, capture_output=True, text=True, timeout=300, check=True)
    return json.loads(result.stdout)

def terraform_checks(directory):
    if not shutil.which('terraform'):
        raise RuntimeError('Terraform CLI required for live validation')
    for args in [['fmt'], ['fmt','-check'], ['init','-backend=false','-input=false'], ['validate','-json']]:
        subprocess.run(['terraform', *args], cwd=directory, check=True, timeout=300)

def run(args):
    run_id = uuid.uuid4().hex[:12]
    folder = ROOT / 'runs' / run_id
    folder.mkdir(parents=True)
    state = {'run_id':run_id,'mode':args.mode,'status':'running','completed':[]}
    save(folder/'state.json',state)
    print('Run:',folder)
    try:
        artifacts = {'request':load(pathlib.Path(args.request))}
        save(folder/'request.json',artifacts['request'])
        for step in load(ROOT/'workflow.json')['steps']:
            agent = step['agent']
            contracts = ROOT/'contracts'/agent
            schema = load(contracts/'output.json')
            envelope = {'run_id':run_id,'step':agent,'inputs':{k:artifacts[k] for k in step['inputs']},'output_contract':schema}
            validate(envelope,load(contracts/'input.json'))
            save(folder/f'{agent}.input.json',envelope)
            result = invoke(agent,envelope,args.mode=='mock')
            validate(result,schema)
            save(folder/f'{agent}.json',result)
            if result['status'] != 'completed':
                raise RuntimeError(f'{agent} did not complete')
            if step['approval'] and not args.auto_approve:
                print(json.dumps(result,indent=2))
                if input(f'Approve {agent}? [y/N] ').lower() != 'y':
                    raise RuntimeError('Approval declined')
            if agent == 'terraform':
                target = folder/'terraform'; target.mkdir()
                for name, content in result['files'].items():
                    if not re.fullmatch(r'[a-zA-Z0-9_-]+\.tf',name):
                        raise ValueError('Unsafe filename')
                    (target/name).write_text(content)
            if agent == 'validation' and not result['passed']:
                raise RuntimeError('Validation agent rejected implementation')
            artifacts[agent] = result
            state['completed'].append(agent); save(folder/'state.json',state)
            print('Completed:',agent)
        if args.mode == 'live':
            terraform_checks(folder/'terraform')
            state['terraform_checks']='passed'
        else:
            state['terraform_checks']='skipped (mock)'
        state['status']='completed'
    except Exception as exc:
        state.update(status='failed',error=str(exc)); raise
    finally:
        save(folder/'state.json',state)
    return folder

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=['mock','live'],default='mock')
    p.add_argument('--request',default=str(ROOT/'examples/request.json'))
    p.add_argument('--auto-approve',action='store_true')
    run(p.parse_args())
