"""Read an immutable safetensors snapshot. Never hand a model directory to a loader."""
from contextlib import contextmanager, ExitStack
import hashlib
import re

from .safe_fs import assert_safe_descendant, is_reparse_or_symlink, safe_read_bytes, safe_read_text


def validate_name(name):
    if (not isinstance(name, str) or len(name) > 180 or ".." in name
            or not re.fullmatch(r"[A-Za-z0-9_.-]+\.safetensors", name)
            or re.search(r"\.(ckpt|pt|pth|bin|pickle)(\.|$)", name, re.I)):
        raise ValueError("Only plain .safetensors LoRA files are allowed")
    return name


def checked(root, name):
    path = root/"ACE-Step"/"loras"/validate_name(name)
    assert_safe_descendant(root, path)
    if is_reparse_or_symlink(root) or is_reparse_or_symlink(path) or not path.is_file():
        raise ValueError("Invalid LoRA file")
    return path


def scan_loras(root):
    folder = root/"ACE-Step"/"loras"
    result = dict(loras=[], rejected=[])
    if not folder.exists():
        return result
    assert_safe_descendant(root, folder)
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() == ".license":
            continue
        try:
            checked(root, path.name)
            result["loras"].append(path.name)
        except (ValueError, OSError, RuntimeError):
            result["rejected"].append(dict(file=path.name, error="仅允许安全的 .safetensors 文件"))
    return result


def snapshot(root, name):
    path = checked(root,name)
    data = safe_read_bytes(root,path.relative_to(root),max_bytes=512<<20)
    license_id = "NOASSERTION"
    for sidecar in (path.with_suffix(".license"),path.with_name(name+".license")):
        if sidecar.exists():
            value = safe_read_text(root,sidecar.relative_to(root),max_bytes=128).strip()
            if value not in ("MIT","Apache-2.0","CC0-1.0"):
                raise ValueError("Unsupported LoRA license")
            license_id = value
            break
    return data, dict(model="ace_step_lora", file=name, license=license_id,
                      sha256=hashlib.sha256(data).hexdigest())


@contextmanager
def mount(decoder, data, strength):
    """PEFT/Kohya linear A/B pairs. Hooks follow model offloading, no base weight writes."""
    import torch
    from safetensors.torch import load
    if not 0 <= strength <= 1:
        raise ValueError("Invalid LoRA strength")
    tensors = load(data)
    modules = dict(decoder.named_modules())
    pairs = {}
    for key, tensor in tensors.items():
        match = re.fullmatch(r"(.+)\.(?:lora_(A|B|down|up)(?:\.default)?\.weight|alpha)", key)
        if not match:
            raise ValueError("Unsupported LoRA tensor")
        name = match[1].removeprefix("base_model.model.").removeprefix("model.").removeprefix("decoder.")
        side = {"down":"A","up":"B"}.get(match[2],match[2])
        pair = pairs.setdefault(name,{})
        if side in pair or not tensor.is_floating_point() or not torch.isfinite(tensor).all():
            raise ValueError("Invalid LoRA tensor")
        pair[side] = tensor
    if not pairs:
        raise ValueError("Empty LoRA")
    with ExitStack() as hooks:
        for name, pair in pairs.items():
            layer = modules.get(name)
            a, b = pair.get("A"), pair.get("B")
            if (not isinstance(layer, torch.nn.Linear) or a is None or b is None
                    or a.ndim != 2 or not 1 <= a.shape[0] <= 512 or a.shape[1] != layer.in_features
                    or b.shape != (layer.out_features,a.shape[0])):
                raise ValueError("Incompatible ACE decoder LoRA")
            scale = strength * float(pair.get(None,a.shape[0])) / a.shape[0]
            def add(module, inputs, output, a=a, b=b, scale=scale):
                x = inputs[0]
                return output + ((x @ a.to(x).T) @ b.to(x).T).to(output)*scale
            hooks.callback(layer.register_forward_hook(add).remove)
        yield
