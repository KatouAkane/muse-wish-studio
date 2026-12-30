"""Install the checked-out MCP server in a disposable test directory."""
from pathlib import Path
import shutil
import subprocess


def install_test_plugin(root: Path) -> Path:
    source = Path(__file__).resolve().parents[1] / "plugin"
    dest = root / "muse-wish-studio"
    shutil.copytree(source / "server", dest / "server")
    for name in ("package.json", "plugin.json"):
        shutil.copyfile(source / name, dest / name)
    # Share only the locked build dependencies. TemporaryDirectory unlinks
    # directory junctions without descending into their targets on Windows.
    modules = (source / "node_modules").resolve(strict=True)
    subprocess.run(["node", "-e", "require('node:fs').symlinkSync(process.argv[1], 'node_modules', 'junction')",
                    str(modules)], cwd=dest, check=True, timeout=15)
    return dest
