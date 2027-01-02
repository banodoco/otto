#!/usr/bin/python3
"""EC2 job runner. Also installed as omp-send and omp-upload."""
import datetime,fcntl,json,os,pathlib,re,shutil,subprocess,sys,tempfile,time
P=pathlib.Path
home=P.home()
os.umask(0o077)
def safe(s):
    s=re.sub(r'(?i)(?:ABSK|AIza|AQ\.|AKIA|ASIA|github_pat_|gh[pousr]_|sk-|ms-|wk-|ak-)[\w+/=.-]{12,}','[redacted]',s)
    return re.sub(r'(?i)(?:authorization|password|api[_-]?key|token|secret)\s*[:=]\s*\S+', '[redacted]',s)
def transfer(path,name):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>100*1024**2:raise ValueError('file')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}',name):raise ValueError('name')
    for attempt in range(3):
        try:
            subprocess.run(['aws','s3','cp',str(path),prefix+name,'--only-show-errors'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=180)
            return
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            if attempt==2:raise
            time.sleep(2**attempt)
def send(role,text):
    path=folder/'messages.jsonl'
    with path.open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        f.write(json.dumps(dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(),role=role,text=safe(text)[:4000]))+'\n')
        f.flush()
        transfer(path,'messages.jsonl')
MIN_BUDGET=60
MAX_BUDGET=7400
def budget(now=None):
    """Seconds this job may run, or None when the authorised deadline leaves too little.

    One deadline: the SSM document's OMP_JOB_TIMEOUT, never past OMP_JOB_DEADLINE_EPOCH,
    so time spent waiting for setup is not lent to the job. Unset means a direct run.
    """
    now=time.time() if now is None else now
    try:
        seconds=int(os.environ.get('OMP_JOB_TIMEOUT',7200))
        if os.environ.get('OMP_JOB_DEADLINE_EPOCH'):seconds=min(seconds,int(os.environ['OMP_JOB_DEADLINE_EPOCH'])-int(now))
    except ValueError:return None
    seconds=min(seconds,MAX_BUDGET)
    return seconds if seconds>=MIN_BUDGET else None
def tail(text,limit=1500):
    """The redacted end of some output. A cut starts at a line boundary, so a secret is never split."""
    if isinstance(text,bytes):text=text.decode('utf-8','ignore')
    text=text or ''
    if len(text)>limit*8:
        parts=text[-limit*8:].split('\n',1)
        text=parts[1] if len(parts)>1 else ''
    return safe(text.strip())[-limit:]
def run(model,workspace,tools,prompt):
    if model.startswith('gcp/gemini-'):model='gcp/google/'+model.split('/',1)[1]
    if not re.fullmatch(r'[\w][\w.:/-]{0,200}',model) or workspace not in ('home','astrid') or tools not in ('on','off'):return 2
    marker=home/('.omp-setup-complete' if workspace=='astrid' else '.omp-cloud-ready')
    fail_marker=home/'.omp-astrid-setup-failed' if workspace=='astrid' else None
    for _ in range(240):
        if marker.is_file():break
        if fail_marker and fail_marker.is_file():
            sys.stderr.write(fail_marker.read_text(errors='replace'))
            return 75
        time.sleep(4)
    else:return 75
    resume=None
    first,_,rest=prompt.partition('\n')
    if first.startswith('RESUME_JOB: ') and re.fullmatch(r'[0-9a-f]{32}',first[len('RESUME_JOB: '):]):
        resume=first[len('RESUME_JOB: '):]
        prompt=rest
    if not prompt.strip():return 2
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    out=folder/'out'
    out.mkdir()
    job_timeout=budget()
    if job_timeout is None:
        send('status','Failed: too little time is left before the job deadline')
        return 75
    session=folder/'session.jsonl'
    cwd=home/'astrid/astrid-dev' if workspace=='astrid' else folder/'work'
    cwd.mkdir(exist_ok=True)
    env={**os.environ,'OMP_JOB_ID':job,'OMP_OUT':str(out)}
    labels={'codex-bedrock':'codex-bedrock (openai.gpt-oss-120b on Bedrock Mantle)','codex-astra':'codex-astra (gpt-6.3-astra via the ChatGPT broker)'}
    label=labels.get(model,model)
    send('status','Started '+label+' in '+workspace)
    if resume:
        source=home/'.omp/jobs'/resume/'session.jsonl'
        if source.is_file() and not source.is_symlink():
            shutil.copy2(source,session)
            send('status','Resuming session from '+resume)
        elif model not in ('codex-modal','codex-bedrock','codex-astra'):
            send('status','Failed: no resumable session for '+resume)
            return 66
    if tools=='on':
        prompt+='\nTo return an artifact, save it in $OMP_OUT using a simple filename. Use omp-send "message" for brief progress. Never return credentials.'
    iscodex=model in ('codex-modal','codex-bedrock','codex-astra')
    if iscodex:
        cmd=['codex','exec','--ephemeral','--skip-git-repo-check','-s','read-only' if tools=='off' else 'workspace-write','-c','approval_policy="never"','-o',str(folder/'last.txt')]
        if model=='codex-modal':
            m=json.loads((home/'.omp/agent/cloud-models.json').read_text())['modal-deepseek']
            env['OMP_MODAL_KEY']=subprocess.check_output([home/'.omp/agent/omp-secret','modal'],text=True).strip()
            for k,v in [('model_provider','modal'),('model_providers.modal.name','Modal'),('model_providers.modal.base_url',m['baseUrl']),('model_providers.modal.env_key','OMP_MODAL_KEY'),('model_providers.modal.wire_api','responses')]:
                cmd.extend(['-c',k+'='+json.dumps(v)])
            cmd+=['-m',m['models'][0]['id']]
            cmd+=['-']
        elif model=='codex-bedrock':
            cmd=[str(home/'.local/bin/omp-codex-bedrock'),'--output',str(folder/'last.txt')]
            if tools=='on':cmd+=['--workspace-write']
        else:
            cmd=[str(home/'.local/bin/omp-codex-astra'),'--output',str(folder/'last.txt')]
            if tools=='on':cmd+=['--workspace-write']
    else:
        ensure=str(home/'.local/bin/omp-ensure')
        env['PATH']=str(home/'.bun/bin')+':'+env['PATH']
        def guard(*args):
            try:
                return subprocess.run([ensure,*args],env=env,capture_output=True,text=True,timeout=750,check=True).stdout.strip()
            except (OSError,subprocess.SubprocessError):return None
        verified=guard('--check')
        repairing=not verified
        if repairing:
            guard()
            verified=guard('--check')
        if not verified:
            send('status','Failed: omp 19.8.10 self-test gate refused job after one repair attempt; inspect ~/.local/bin/omp-ensure')
            return 78
        env['PATH']=str(P(verified).parent/'aws/dist')+':'+env['PATH']
        os.environ['PATH']=env['PATH']
        if guard('--budget') is None:
            send('status','Warning: failed to apply OMP image policy')
        if model.startswith(('gcp/google/gemini-','gcp-native/gemini-')):
            cmd=['bash','-c','PATH="$1:$PATH"; shift; exec "$@"','omp-vertex',
                 str(P(verified).parent),str(home/'.local/bin/omp-vertex'),model.split('/')[-1]]
        else:
            cmd=[verified,'--model',model]
        if not resume:
            import uuid
            header=dict(type='session',version=3,id=str(uuid.uuid4()),cwd=str(cwd),
                        timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat())
            session.write_text(json.dumps(header)+'\n')
        cmd+=['--resume',str(session),'--no-title','--no-extensions','-p']
        if tools=='off':cmd+=['--no-tools','--no-skills','--no-rules','--system-prompt','Reply to the user directly without tools.']
    if workspace=='astrid':
        cmd=['bash','-c','source "$(astrid-env path)/activate.sh" && exec "$@"','omp-job',*cmd]
    uploaded=[]
    def upload():
        """The session and up to 50 artifacts, once. An error name, or None."""
        if uploaded:return None
        uploaded.append(1)
        try:
            if session.is_file() and not session.is_symlink() and session.stat().st_size<=50*1024**2:
                shutil.copy2(session,out/'session.jsonl')
                transfer(out/'session.jsonl','session.jsonl')
        except Exception:
            pass
        try:
            for path in sorted(out.iterdir())[:50]:
                if path.name not in ('messages.jsonl','session.jsonl') and path.is_file() and not path.is_symlink():transfer(path,path.name)
        except Exception as e:
            return type(e).__name__
    try:
        try:
            p=subprocess.run(cmd,cwd=cwd,env=env,input=prompt,text=True,capture_output=True,timeout=job_timeout)
        except subprocess.TimeoutExpired as e:
            note=tail(e.stderr)
            if note:sys.stderr.write(note+'\n')
            send('status','Timed out after '+str(job_timeout)+' seconds'+(': '+note if note else ''))
            return 124
        if p.returncode:
            reason='Provider or client failure'
            for sig in ('The provided request is not valid','eligible paid billing account','prepayment credits are depleted','Operation not allowed','NOT_AUTHORIZED','PERMISSION_DENIED','not found','RESOURCE_EXHAUSTED','rate limit','not available','permission denied','INVALID_ARGUMENT','UNAUTHENTICATED'):
                if sig.lower() in (p.stdout+p.stderr).lower():reason=sig;break
            note=tail(p.stderr)
            if note:sys.stderr.write(note+'\n')
            send('status',reason+' (exit '+str(p.returncode)+')'+(': '+note if note else ''))
            return p.returncode if 0<p.returncode<=255 else 1
        reply=(folder/'last.txt').read_text() if iscodex else p.stdout.strip()
        if not reply.strip():
            send('status','No response')
            return 1
        send('assistant',reply)
        failed=upload()
        if failed:
            send('status','Artifact transfer failed ('+failed+'). Check output names, sizes and S3 access.')
            return 1
        send('status','Completed')
        print(safe(reply)[-6000:])
        return 0
    finally:
        # Every exit path, timeout and failure included, keeps the artifacts it made.
        try:upload()
        except Exception:pass
if __name__=='__main__':
    tool=P(sys.argv[0]).name
    job=sys.argv[4] if tool=='omp-job' else os.environ.get('OMP_JOB_ID','')
    if not re.fullmatch('[a-f0-9]{32}',job):sys.exit(2)
    folder=home/'.omp/jobs'/job
    prefix='s3://'+os.environ['OMP_BUCKET']+'/workspace/jobs/'+job+'/'
    try:
        if tool=='omp-send':send('status',' '.join(sys.argv[1:]))
        elif tool=='omp-upload':
            f=P(sys.argv[1])
            if f.name=='messages.jsonl':sys.exit(2)
            transfer(f,f.name)
        else:sys.exit(run(*sys.argv[1:4],sys.stdin.read(12000)))
    except Exception as e:
        print('Job failed: '+type(e).__name__,file=sys.stderr)
        sys.exit(1)
