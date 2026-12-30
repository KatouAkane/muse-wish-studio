"""Build the optional Windows AVX2 DSP helpers with the local Visual C toolchain."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    src = Path(__file__).resolve().parents[1] / "studio_core" / "audio" / "mix_kernels.c"
    digest = sha256(src.read_bytes()).hexdigest()[:16]
    target = src.with_name(f"_mix_avx2_{digest}.dll")
    where = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([where, "-latest", "-products", "*", "-requires",
                                  "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                  "-property", "installationPath", "-utf8"], encoding="utf-8").strip()
    if not vs:
        raise SystemExit("Visual C x64 tools not installed.")
    setup = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    # Only the child shell gets the compiler environment.
    settings = subprocess.check_output(["cmd.exe", "/d", "/u", "/c", "call vcvars64.bat >nul && set"],
                                       cwd=setup.parent)
    env = dict(line.split("=", 1) for line in settings.decode("utf-16le").splitlines()
               if "=" in line and not line.startswith("="))
    compiler = Path(env["VCToolsInstallDir"]) / "bin/Hostx64/x64/cl.exe"
    with tempfile.TemporaryDirectory(prefix="mw_mix_build_") as tmp:
        subprocess.run([compiler, "/nologo", "/O2", "/LD", "/MD", "/fp:precise", "/arch:AVX2",
                        "/utf-8", "/W4", src, "/link", "/OUT:mix.dll"],
                       env=env, cwd=tmp, check=True)
        shutil.copyfile(Path(tmp) / "mix.dll", target)
    print("Built", target.name)


if __name__ == "__main__":
    main()
