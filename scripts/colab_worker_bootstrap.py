"""Provision the audited Phase 2 worker in a disposable Linux GPU runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TUNNEL = "https://github.com/cloudflare/cloudflared/releases/download/2025.8.1/cloudflared-linux-amd64"


def install():
    from scripts.verify_phase2_lock import format_pip_specs, _stream_pinned_url_to_file
    lock = json.loads((ROOT/"scripts/phase2_lock.json").read_text())
    verifier = [sys.executable,str(ROOT/"scripts/verify_phase2_lock.py")]
    def run(*args):
        subprocess.run(args,cwd=ROOT,check=True,timeout=2400)
    run(*verifier,"--check-install")
    pip = [sys.executable,"-m","pip","install"]
    run(*pip,*format_pip_specs(lock,"build_tools"))
    run(*pip,*format_pip_specs(lock,"pytorch"),"--index-url",lock["pytorch_cuda_index"])
    specs = [s for group in ("runtime","model_inference","alchemy_deps","alchemy")
             for s in format_pip_specs(lock,group)]
    isolated = [s for s in specs if lock["pinned_packages"][s.split("==")[0].split("[")[0]].get("no_deps")]
    run(*pip,*(s for s in specs if s not in isolated))
    run(*pip,"--no-build-isolation","--no-deps",*isolated)
    run(*verifier,"--verify-packages","build_tools","pytorch","runtime","model_inference","alchemy_deps","alchemy")
    models = ROOT/".phase2_models"
    run(*verifier,"--sync-repos",str(models))
    target = models/"Demucs/955717e8-8726e21a.th"
    target.parent.mkdir(exist_ok=True)
    _stream_pinned_url_to_file("https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/"+target.name,
                               target,"8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4")


def expired(state, minutes):
    return state.shutdown.is_set() or (not state.busy and time.monotonic()-state.last_request>=minutes*60)


def serve(minutes=30):
    import uvicorn
    from scripts.gpu_worker_server import create_gpu_worker_app
    binary = ROOT/"cloudflared"
    with urllib.request.urlopen(TUNNEL,timeout=60) as resp:
        raw = resp.read(80<<20)
    if hashlib.sha256(raw).hexdigest()!="a66353004197ee4c1fcb68549203824882bba62378ad4d00d234bdb8251f1114":
        raise RuntimeError("Tunnel binary checksum mismatch")
    binary.write_bytes(raw)
    binary.chmod(0o700)
    token = os.environ["MUSEWISH_WORKER_TOKEN"] = secrets.token_urlsafe(40)
    app = create_gpu_worker_app()
    server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8019,access_log=False,log_level="error"))
    thread = threading.Thread(target=server.run,daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(.1)
    else:
        raise RuntimeError("Worker startup failed")
    tunnel = subprocess.Popen([str(binary),"tunnel","--no-autoupdate","--url","http://127.0.0.1:8019"],
                              stderr=subprocess.PIPE,text=True,env={k:v for k,v in os.environ.items()
                              if k!="MUSEWISH_WORKER_TOKEN"})
    urls = queue.Queue()
    def collect():
        for line in tunnel.stderr:
            match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com",line)
            if match:
                urls.put(match.group())
    threading.Thread(target=collect,daemon=True).start()
    try:
        print("MuseWish  /  Worker URL",urls.get(timeout=60),"\nBearer Token",token,flush=True)
        while thread.is_alive() and tunnel.poll() is None and not expired(app.state,minutes):
            time.sleep(1)
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        tunnel.terminate()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--install",action="store_true")
    parser.add_argument("--idle",type=int,default=30,choices=range(1,181))
    args=parser.parse_args()
    if args.install:
        install()
    else:
        serve(args.idle)
