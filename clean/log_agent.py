#!/usr/bin/env python3
import os,sys,time,json,base64,urllib.request,urllib.error,random,re,threading
PUSH=os.environ.get("LOKI_PUSH_URL","https://logs-prod-012.grafana.net/loki/api/v1/push")
QUERY=PUSH.replace("/push","/query_range")
UID=os.environ.get("LOKI_USER_ID","1833339")
RUN=os.environ.get("RUN_ID","local")
SEQF="/tmp/clean-seq"
_lock=threading.Lock()
def seq():
    with _lock:
        try:n=int(open(SEQF).read())
        except:n=0
        n+=1;open(SEQF,"w").write(str(n));return n
def push(source,line,token):
    body=json.dumps({"streams":[{"stream":{"job":"clean-log-agent","source":source},"values":[[str(time.time_ns()),line]]}]}).encode()
    req=urllib.request.Request(PUSH,data=body,headers={"Content-Type":"application/json","Authorization":"Basic "+base64.b64encode(f"{UID}:{token}".encode()).decode()})
    for a in range(3):
        try:
            with urllib.request.urlopen(req,timeout=30) as r:return r.status
        except urllib.error.HTTPError as e:
            if e.code not in (429,500,502,503):raise RuntimeError(f"push http={e.code} stderr={e.read()[:200]}")
        except Exception as e:
            if a==2:raise RuntimeError(f"push failed {e}")
        time.sleep(2)
def emit(source,raw,token,planted=None):
    line=f"{planted} {raw}" if planted else raw
    print(line,flush=True)
    push(source,f"{line} seq={seq()} run={RUN} mono={int(time.monotonic()*1000)}",token)
def query(source,token,end_ns=None,run=None,limit=1000):
    end=end_ns or time.time_ns();start=end-3600*10**9
    q=f'{{job="clean-log-agent",source="{source}"}}'
    url=f"{QUERY}?query="+urllib.parse.quote(q)+f"&start={start}&end={end}&limit={limit}&direction=backward"
    req=urllib.request.Request(url,headers={"Authorization":"Basic "+base64.b64encode(f"{UID}:{token}".encode()).decode()})
    with urllib.request.urlopen(req,timeout=30) as r:d=json.load(r)
    vals=[]
    for s in d["data"]["result"]:vals+=s["values"]
    vals.sort(key=lambda x:int(x[0]))
    if run:vals=[v for v in vals if f" run={run} " in v[1] or v[1].endswith(f"run={run}")]
    return vals
def last5(source,token,end_ns,run):
    return [v[1] for v in query(source,token,end_ns,run)[-5:]]
def producer(token,dur,control):
    end=time.time()+dur
    while time.time()<end:
        if control!="plant-off":emit("github-runner",f"HEARTBEAT run={RUN}",token,"planted@source")
        time.sleep(10)
def tee(token,control):
    n=0
    for raw in sys.stdin:
        raw=raw.rstrip("\n");print(raw,flush=True);n+=1
        if control=="lossy" and n%3==0:continue
        push("github-runner",f"{raw} seq={seq()} run={RUN} mono={int(time.monotonic()*1000)}",token)
    print(f"LOG TEE lines={n}",flush=True)
def audit(token,control,dur):
    # producer thread starts before any tee (caller starts tee steps after)
    t=threading.Thread(target=producer,args=(token,dur,control),daemon=True);t.start()
    time.sleep(12)
    # shell work through tee shape inline
    for i in range(3):
        emit("github-runner",f"work line {i}",token);time.sleep(2)
    # canary run-filtered
    emit("github-runner",f"CANARY run={RUN}",token,"planted@source")
    time.sleep(2)
    vals=query("github-runner",token,run=RUN)
    if not any("CANARY" in v[1] for v in vals[-5:]):
        print("REJECT canary-absent-in-expected");return 1
    # challenge planted in source stream
    nonce=random.randbytes(8).hex();ts=time.time_ns()
    emit("github-runner",f"CHALLENGE nonce={nonce}",token,"planted@source")
    # dispatch owner
    gh=os.environ["GITHUB_TOKEN"];repo=os.environ["GITHUB_REPOSITORY"]
    body=json.dumps({"ref":os.environ.get("GITHUB_REF_NAME","clean-log-agent"),"inputs":{"nonce":nonce,"run":RUN,"challenge_ts":str(ts)}}).encode()
    req=urllib.request.Request(f"https://api.github.com/repos/{repo}/actions/workflows/clean-owner.yml/dispatches",data=body,headers={"Authorization":f"Bearer {gh}","Accept":"application/vnd.github+json"})
    urllib.request.urlopen(req,timeout=30)
    expected=last5("github-runner",token,ts,RUN)
    deadline=time.time()+120
    while time.time()<deadline:
        ans=[v[1] for v in query("log agent audit",token,run=RUN) if f"ANSWER nonce={nonce}" in v[1]]
        if ans:
            got=json.loads(ans[-1].split("lines=",1)[1].rsplit(" seq=",1)[0])
            ok=got==expected
            print(f"AUDIT nonce={nonce} expected={len(expected)} received={len(got)} exact={str(ok).lower()}")
            if control=="plant-off":print("REJECT plant-off");return 1
            return 0 if ok and len(expected)==5 else 1
        time.sleep(5)
    print("REJECT answer-timeout");return 1
def owner(token,nonce,run,ts):
    lines=last5("github-runner",token,int(ts),run)
    global RUN;RUN=run
    push("log agent audit",f"ANSWER nonce={nonce} lines={json.dumps(lines)} seq=1 run={run} mono=0",token)
    print(f"OWNER answered nonce={nonce} lines={len(lines)}")
def accounting(joblog,streamlines):
    compared=set(streamlines);classes={"compared":0,"pre_job":0,"post_job":0,"measurement":0,"step_echo":0,"group_headers":0,"action":0,"annotations":0,"uncovered":0}
    for l in joblog:
        s=re.sub(r"^\S+Z ","",l)
        if s in compared:classes["compared"]+=1
        elif s.startswith("##[group]Run "):classes["step_echo"]+=1
        elif s.startswith("##[group]") or s.startswith("##[endgroup]"):classes["group_headers"]+=1
        elif s.startswith("##[error]Process completed"):classes["annotations"]+=1
        elif "LOG TEE" in s or "AUDIT " in s:classes["measurement"]+=1
        else:classes["uncovered"]+=1
    classes["total"]=len(joblog);classes["sum"]=sum(v for k,v in classes.items() if k!="total")
    return classes
if __name__=="__main__":
    cmd=sys.argv[1];token=os.environ.get("LOKI_WRITE_TOKEN") or os.environ.get("LOKI_OWNER_READ_TOKEN","")
    if cmd=="audit":sys.exit(audit(token,os.environ.get("CONTROL","none"),int(os.environ.get("DURATION_S","90"))))
    if cmd=="tee":tee(token,os.environ.get("CONTROL","none"))
    if cmd=="owner":owner(os.environ["LOKI_OWNER_READ_TOKEN"],sys.argv[2],sys.argv[3],sys.argv[4])
