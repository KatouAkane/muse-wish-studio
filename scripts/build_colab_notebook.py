"""Embed only the worker's source dependencies. No user files or output cells."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("studio_core/__init__.py","studio_core/models.py","studio_core/lora.py","studio_core/safe_fs.py","studio_core/_posix_fs.py",
         "scripts/gpu_worker_server.py","scripts/gpu_alchemy.py","scripts/phase2_lock.json",
         "scripts/verify_phase2_lock.py","scripts/colab_worker_bootstrap.py","LICENSE")


def notebook():
    source = {p:(ROOT/p).read_text(encoding="utf8") for p in FILES}
    code = '''#@title 安装并启动一次性 GPU 会话
idle_minutes = 30 #@param {type:"integer"}
from google.colab import runtime, output
try:
    import tempfile, pathlib, subprocess, sys, os
    files = '''+repr(source)+'''
    with tempfile.TemporaryDirectory() as work:
        root = pathlib.Path(work)
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data, encoding="utf8")
        python = str(root/"env/bin/python")
        subprocess.run([sys.executable,"-m","venv",str(root/"env")],check=True,timeout=180)
        cmd = [python,"-u","scripts/colab_worker_bootstrap.py"]
        subprocess.run(cmd+["--install"],cwd=root,check=True,timeout=5400)
        subprocess.run(cmd+["--idle",str(idle_minutes)],cwd=root,check=True)
finally:
    runtime.unassign()
'''
    return {"nbformat":4,"nbformat_minor":5,"metadata":{"accelerator":"GPU",
            "colab":{"private_outputs":True},"kernelspec":{"name":"python3","display_name":"Python 3"}},
            "cells":[{"cell_type":"markdown","id":"instructions","metadata":{},"source":[
            "# MuseWish Studio · GPU 临时会话\n",
            "仅在允许交互式远程推理及 HTTPS 隧道的运行时使用。选择 GPU，运行全部，等候锁定模型下载。建议至少 60 GB 可用空间。\n",
            "将临时连接卡填入本机引擎面板，勿保存或共享输出。受隧道上传限制，请优先使用短段。使用完毕点击释放 Colab 实例。\n",
            "默认空闲 30 分钟申请释放。强制中断、资源耗尽或平台错误后请核查运行时列表。"]},
            {"cell_type":"code","id":"launch","metadata":{"cellView":"form"},"execution_count":None,
             "outputs":[],"source":code.splitlines(keepends=True)}]}


if __name__=="__main__":
    target = ROOT/"notebooks/musewish_colab_gpu_worker.ipynb"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(notebook(),ensure_ascii=False,indent=1)+"\n",encoding="utf8",newline="\n")
