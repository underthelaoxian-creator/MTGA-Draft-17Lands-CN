"""Run from the verified new EXE while Windows releases the old image."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from tkinter import messagebox

LEGACY = {
    107794302: "cc9a18e75b2d6e60e3a4d3ab889f4ef9eb6edc455311b2018ed79198b48f2239",
    107786645: "e3aa100e87cacb46b9350e24f08b98eee0d7e9d5d64653a217b8f126cf8d78e5",
    107779634: "3c590e326ae507cb042d4682e1e88ee6c742bc90846bd2ac5bca2997bf213366",
    107782277: "a60a5f0b9a746a79d3d4c282ee9909b023b155e5420adf75296bb871885a4787",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def launch(path, *args):
    return subprocess.Popen([str(path), *args], cwd=path.parent,
                            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def checked_copy(source, expected, suffix):
    with tempfile.NamedTemporaryFile(dir=source.parent, prefix=source.name + ".",
                                     suffix=suffix, delete=False) as out:
        result = Path(out.name)
        try:
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, out)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            if digest(result) != expected:
                raise ValueError("复制校验失败")
            return result
        except Exception:
            out.close()
            result.unlink(missing_ok=True)
            raise


def _replace_checked(source, target, expected_target):
    """Windows can briefly lock either EXE, including during rollback."""
    deadline = time.monotonic() + 45
    while True:
        if target.is_symlink() or digest(target) != expected_target:
            raise ValueError("目标程序已变化，已取消替换")
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.5)


def install(new, old, expected, previous, start=launch):
    if (new.parent != old.parent or old.suffix.lower() != ".exe"
            or old.is_symlink() or new.is_symlink() or old.samefile(new)
            or digest(old) != previous):
        raise ValueError("原程序已变化，已取消替换")
    temp = checked_copy(new, expected, ".tmp")
    try:
        backup = checked_copy(old, previous, ".bak")
        _replace_checked(temp, old, previous)
        try:
            start(old)
        except OSError:
            restore = checked_copy(backup, previous, ".tmp")
            try:
                _replace_checked(restore, old, expected)
            finally:
                restore.unlink(missing_ok=True)
            raise
        return backup
    finally:
        temp.unlink(missing_ok=True)


def legacy_targets(new):
    for file in new.parent.glob("*.exe"):
        try:
            if file == new or file.is_symlink():
                continue
            known = LEGACY.get(file.stat().st_size)
            if known and digest(file) == known:
                yield file, known
        except OSError:
            continue


def bootstrap(build):
    new = Path(sys.executable)
    args = sys.argv[1:]
    explicit = args[:1] == ["--cn-install"]
    if not explicit and (args or new.name.lower() != f"mtga-draft-cn-{build}.exe"):
        return
    try:
        if explicit:
            _, name, previous, expected = args
            if Path(name).name != name or ":" in name:
                raise ValueError("无效的文件名")
            old = new.parent / name
        else:
            candidates = list(legacy_targets(new))
            if not candidates:
                return
            if len(candidates) == 1:
                old, previous = candidates[0]
            else:
                from tkinter.filedialog import askopenfilename
                selected = askopenfilename(initialdir=new.parent, filetypes=[("程序", "*.exe")],
                    title="发现多个旧版，请选择原快捷方式指向的程序（取消则仅运行新版）")
                if not selected:
                    return
                old = Path(selected)
                previous = dict(candidates).get(old)
                if not previous:
                    raise ValueError("选择的文件不是已验证的旧版")
            expected = digest(new)
        install(new, old, expected, previous)
    except (OSError, ValueError) as error:
        messagebox.showerror("更新未完成", f"请关闭其他运行中的副本并检查目录权限。\n{error}\n新版位置：{new}\n备份如已生成，位于同目录的 .bak 文件中。")
        if not explicit:
            return
    raise SystemExit(0)
