"""Windows service owner for the native and Edge shells."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler, Request, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio_core.safe_fs import resolve_data_root
DATA_ROOT = resolve_data_root(ROOT)
GPU_PY = Path(os.environ.get("MUSEWISH_GPU_VENV", str(DATA_ROOT / ".venv-gpu"))) / "Scripts/python.exe"
URL = "http://127.0.0.1:8765"
GPU = "http://127.0.0.1:8019"


class Direct(HTTPRedirectHandler):
    def redirect_request(self,*args):
        raise RuntimeError("Unexpected service redirect")


def request(path, post=False, timeout=None):
    client = build_opener(ProxyHandler({}),Direct())
    try:
        with client.open(Request(path,b"{}" if post else None,
                                 {"Content-Type":"application/json"}),timeout=timeout or (5 if post else .6)) as r:
            return json.loads(r.read(65536))
    except OSError:
        return {}


def healthy(gpu, url=URL, projects=DATA_ROOT/"projects"):
    h=request(GPU+"/health" if gpu else url+"/api/health")
    if not h:
        return False
    if gpu:
        if "models" not in h or "idle_unload_sec" not in h:
            raise RuntimeError("Unexpected worker")
    elif h.get("service")!="musewish-studio-backend" or Path(h["projects_dir"]).resolve()!=projects.resolve():
        raise RuntimeError("Port 8765 belongs to a different workspace")
    return h.get("status")=="ok"


def ensure(stack,gpu=False, *, url=URL, projects=DATA_ROOT/"projects"):
    from backend._windows_commit_process import _contained_child,kernel
    if healthy(gpu,url,projects):
        return False
    command = ([str(GPU_PY),str(ROOT/"scripts/desktop_host.py"),"--worker"]
               if gpu else [sys.executable,str(Path(__file__).resolve()),"--backend",url,str(projects)])
    _,proc,writer,reader=stack.enter_context(_contained_child(command,ROOT,allow_descendants=True))
    def drain():
        # A windowed native launcher may not have a console.
        try:
            while chunk := reader.read1(16384):
                if sys.stderr:
                    sys.stderr.buffer.write(chunk)
        except (OSError,ValueError):
            return
    threading.Thread(target=drain,daemon=True).start()
    def close():
        writer.close()
        kernel.WaitForSingleObject(proc,3000 if not gpu else 100)
    stack.callback(close)
    for _ in range(180):
        if healthy(gpu,url,projects):
            return True
        if kernel.WaitForSingleObject(proc,150)==0:
            raise RuntimeError("Service exited before readiness")
    raise TimeoutError("Service startup timed out")


def edge():
    for key in ("ProgramFiles(x86)","ProgramFiles","LOCALAPPDATA"):
        path=Path(os.environ.get(key,""))/"Microsoft/Edge/Application/msedge.exe"
        if path.is_file():
            return path
    raise FileNotFoundError("Microsoft Edge not found")


def edge_app():
    import ctypes
    from ctypes import wintypes as w
    user=ctypes.WinDLL("user32")
    user.IsWindowVisible.argtypes=[w.HWND]
    user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        with subprocess.Popen([str(edge()),"--user-data-dir="+profile,"--app="+URL,
                               "--no-first-run","--disable-background-mode","--disable-features=msEdgeStartupBoost"]) as proc:
            visible=False
            @ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
            def check(hwnd,_):
                nonlocal visible
                owner=w.DWORD()
                user.GetWindowThreadProcessId(hwnd,ctypes.byref(owner))
                if owner.value==proc.pid and user.IsWindowVisible(hwnd):
                    visible=True
                return True
            last=time.monotonic()+25
            while proc.poll() is None:
                visible=False
                user.EnumWindows(check,0)
                if visible:
                    last=time.monotonic()
                if time.monotonic()-last>2:
                    proc.terminate()
                    break
                time.sleep(.3)


def backend():
    import uvicorn
    from backend.app import create_app
    url, folder = sys.argv[2:4]
    projects = Path(folder)
    if projects != DATA_ROOT/"projects":
        os.environ["MUSEWISH_CONTROL_DIR"] = str(projects.parent/"control")
    app=create_app(projects_dir=projects)
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=int(url.rsplit(":",1)[1]),access_log=False))
    def monitor():
        sys.stdin.buffer.read()
        server.should_exit=True
    threading.Thread(target=monitor,daemon=True).start()
    with ExitStack() as workers:
        guard=threading.Lock()
        def start_gpu():
            with guard:
                if GPU_PY.exists():
                    ensure(workers,True)
        app.state.audio_router.start_gpu=start_gpu
        server.run()


def main():
    if "--check" in sys.argv:
        import fastapi,uvicorn,numpy,scipy,soundfile
        from backend._windows_commit_process import _contained_child,kernel
        conf=json.loads((ROOT/"desktop-tauri/tauri.conf.json").read_text(encoding="utf8"))
        assert conf["app"]["windows"][0]["url"]==URL and conf["version"]=="3.0.0"
        with _contained_child([sys.executable,"-c","import time;time.sleep(15)"],ROOT,allow_descendants=True) as child:
            assert kernel.WaitForSingleObject(child[1],50)==258
        import socket
        with tempfile.TemporaryDirectory() as temp:
            projects = Path(temp)/"projects"
            with socket.socket() as probe:
                probe.bind(("127.0.0.1",0))
                url = "http://127.0.0.1:"+str(probe.getsockname()[1])
            with ExitStack() as owner:
                if not ensure(owner,url=url,projects=projects):
                    raise RuntimeError("Expected an owned backend")
                status = request(url+"/api/engines/status",timeout=20)
                print("[CHECK] Local VRAM",status["hardware_gb"],"GB, tier",status["recommended_tier"])
                with ExitStack() as guest:
                    if ensure(guest,url=url,projects=projects):
                        raise RuntimeError("Duplicate backend")
                if not healthy(False,url,projects):
                    raise RuntimeError("Guest closed the shared backend")
            if healthy(False,url,projects):
                raise RuntimeError("Backend outlived owner")
        print("[CHECK] Job tree, start, attach, exit and desktop config OK",shutil.which("cargo") or edge())
        return
    if "--worker" in sys.argv:
        if os.environ.get("MUSEWISH_REMOTE_GPU_URL"):
            os.environ.pop("MUSEWISH_WORKER_TOKEN",None)
        from scripts.gpu_worker_server import main as run_worker
        return run_worker([])
    if "--backend" in sys.argv:
        return backend()
    with ExitStack() as services:
        ensure(services)
        try:
            if "--gpu" in sys.argv:
                ensure(services,True)
            if "--host" in sys.argv:
                print("ready",flush=True)
                sys.stdin.buffer.read()
            else:
                edge_app()
        finally:
            if healthy(True):
                request(GPU+"/v1/free",True)


if __name__=="__main__":
    main()
