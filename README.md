# AI-PDLC deterministic happy path
Python 3.10+, GitHub Copilot CLI authenticated for live mode, Terraform CLI for live checks. No Azure deployment is performed by the runtime.

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py --mode mock --auto-approve
```
Mock uses fixed fixtures, not AI; Terraform checks are skipped. Inspect runs/<id>/state.json and artifacts.

## Live
Install/authenticate GitHub Copilot CLI using https://docs.github.com/en/copilot/how-tos/set-up/install-copilot-cli . Verify `copilot --help` supports --agent, --prompt and --silent. Run from repository root:
```bash
python run.py --mode live
```
Approve feature and design interactively. No blanket tool approvals are passed; agent skill reads may need CLI permissions depending on version. The adapter expects pure JSON stdout and fails closed on invalid output. Live mode requires provider download access for terraform init. Never run with production credentials; generated Terraform is untrusted code. Use an isolated disposable environment with no secrets and restricted network for live execution/validation. Markdown instructions are not a security sandbox. Terraform validation does not prove security or acceptance compliance; agent review is advisory. No terraform plan/apply is invoked. CLI integration is not live-tested. If your CLI version differs, adjust only invoke() in run.py.

## Architecture
workflow.json selects agents and dependencies. contracts/ contains per-step JSON schemas. .github/agents and .github/skills contain static reasoning instructions. Python passes a JSON envelope, validates inputs and outputs, persists artifacts, handles approval and stops on failure. All prior artifacts are supplied for simplicity. Generated code is returned as JSON and written by Python, not by the agent. No automatic retries, resume, parallelism or production policy enforcement in this demo.

## Tests
```bash
python -m unittest discover -s tests -v
```

## Web dashboard

Run `python dashboard.py` and open http://127.0.0.1:8765. Load the example, choose Mock mode and click Run workflow. Approve the two gates in the chat panel. Click any agent to inspect its recorded execution timeline, input envelope, contracts and output. Live mode uses the existing Copilot CLI adapter and Terraform checks. The chat is a request/approval interface, not a general-purpose chatbot. Mock outputs are fixed fixtures. Runtime events are observable orchestration steps, not internal model reasoning or confirmed skill calls. Runs persist under `runs/<id>/dashboard.json`; the web UI only tracks runs in the current server process. Local single-user demo, not an authenticated production service. The original CLI remains available.
