"""Signed Windows releases of the Chinese edition."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from src.constants import APPLICATION_VERSION
from src.app_update import UPDATE_LATEST_URL
import json
import os
import re
from src.cn_install import digest as file_hash, launch
import sys
import tempfile
import threading
from pathlib import Path
from tkinter import messagebox

import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

BUILD = 6
REPO = "underthelaoxian-creator/MTGA-Draft-17Lands-CN"
PUBLIC = "517d0369d218616fbe753430bff6e57be171c4efdb1239ba8b512afbb69a694f"
ASSET = "MTGA-Draft-CN.exe"


def repository():
    if REPO:
        return REPO
    cfg = Path(sys.executable).with_name("MTGA-CN.channel")
    if not cfg.is_file():
        return ""
    repo = cfg.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", repo):
        raise ValueError("发布地址无效")
    return repo


def verify(raw):
    obj = json.loads(raw)
    payload = bytes.fromhex(obj["payload"])
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(
        bytes.fromhex(obj["signature"]), payload)
    data = json.loads(payload)
    if (data["product"] != "MTGA-Draft-CN-win64" or type(data["build"]) is not int
            or not 0 < data["size"] <= 512*1024*1024
            or not re.fullmatch("[0-9a-f]{64}",data["sha256"])):
        raise ValueError("版本清单无效")
    return data


def latest(repo):
    with requests.get(f"https://github.com/{repo}/releases/latest/download/update.json",
                      stream=True,timeout=(5,12)) as response:
        response.raise_for_status()
        return verify(response.raw.read(16384))


def download(repo, info, folder):
    url = f"https://github.com/{repo}/releases/download/cn-{info['build']}/{ASSET}"
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=folder,prefix="MTGA-CN-",suffix=".part",delete=False) as f:
        tmp = Path(f.name)
    try:
        with requests.get(url,stream=True,timeout=(8,40)) as response, tmp.open("wb") as out:
            response.raise_for_status()
            for block in response.iter_content(262144):
                if out.tell()+len(block)>info["size"]:
                    raise ValueError("文件长度异常")
                digest.update(block)
                out.write(block)
        if tmp.stat().st_size!=info["size"] or digest.hexdigest()!=info["sha256"]:
            raise ValueError("文件校验失败")
        dest=folder/f"MTGA-Draft-CN-{info['build']}.exe"
        if dest == Path(sys.executable):
            dest=folder/f"MTGA-CN-{info['sha256'][:16]}.exe"
        if dest.exists():
            with dest.open("rb") as existing:
                if hashlib.file_digest(existing,"sha256").hexdigest()!=info["sha256"]:
                    raise FileExistsError(dest)
        else:
            tmp.rename(dest)
        return dest
    finally:
        tmp.unlink(missing_ok=True)


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?", version):
        raise ValueError("版本号无效")
    parts = [int(part) for part in version.split(".")]
    return tuple((parts + [0])[:3])


def official_version():
    base = "https://github.com/unrealities/MTGA_Draft_17Lands/releases/"
    tag = None
    try:
        with requests.get(base+"latest", allow_redirects=False, stream=True, timeout=(4, 7)) as response:
            target = response.headers.get("Location", "")
            if response.is_redirect and target.startswith(base+"tag/"):
                tag = target[len(base+"tag/"):]
    except requests.RequestException:
        pass
    if not tag:
        with requests.get(UPDATE_LATEST_URL, timeout=(4, 7)) as response:
            response.raise_for_status()
            release = response.json()
        if release.get("draft") or release.get("prerelease"):
            raise ValueError("非正式版")
        tag = release["tag_name"]
    match = re.fullmatch(r"(?:MTGA_Draft_Tool_)?[Vv](\d{1,4})(\d{2})", tag)
    if match:
        return f"{int(match[1])}.{match[2]}"
    version = re.sub(r"^(?:MTGA_Draft_Tool_)?[Vv]?", "", tag)
    version_key(version)
    return version


def query_versions(repo):
    # No UI calls from either network request. Only the signed CN manifest
    # may supply a download. One unavailable channel cannot hide the other.
    with ThreadPoolExecutor(max_workers=2) as workers:
        upstream = workers.submit(official_version)
        chinese = workers.submit(latest, repo) if repo else None
        try:
            original = upstream.result()
        except Exception:
            original = None
        try:
            info = chinese.result() if chinese is not None else None
            if info is not None:
                version_key(info["version"])
        except Exception:
            info = None
    return original, info


def version_report(original, info):
    local = version_key(APPLICATION_VERSION)
    offered = info and info["build"] > BUILD
    available = version_key(info["version"]) if info else local
    waiting = bool(original and version_key(original) > max(local, available))
    cn = f"{info['version']} CN-{info['build']}" if info else "未能获取或验证"
    lines = [f"当前汉化版：{APPLICATION_VERSION} CN-{BUILD}",
             f"最新原版：{original or '暂时无法获取'}",
             f"最新汉化版：{cn}"]
    if waiting:
        lines.append("原版已有更新，正在等待对应的汉化版。")
    if offered:
        lines.append("已有可下载的中文增强版。")
    elif info and info["build"] < BUILD:
        lines.append("本机版本领先于已发布的汉化版。")
    elif info and not waiting:
        lines.append("当前已是最新中文增强版。")
    if not original or not info:
        lines.append("部分版本信息不可用，请稍后在工具菜单重试。")
    return "\n".join(lines), waiting


def check(menu, manual=False):
    root=menu.root
    def notify(text):
        messagebox.showinfo("原版与汉化版更新",text,parent=root)
    if getattr(menu,"cn_busy",False):
        if manual:
            notify("正在检查或下载更新，请稍候。")
        return
    menu.cn_busy=True
    def run():
        downloading=False
        try:
            repo=repository()
            original, info = query_versions(repo)
            report, waiting = version_report(original, info)
            if not info or info["build"] <= BUILD:
                if manual or waiting:
                    root.after(0, notify, report)
                return
            answer=[]
            ready=threading.Event()
            def prompt():
                try:
                    answer.append(messagebox.askyesno("中文增强版更新",
                        report + "\n\n" + f"发现新版 CN-{info['build']}（{info['size']/1048576:.1f} MB）。\n下载完成后可选择重启。重启时将备份旧版并替换原程序，快捷方式保持不变。现在下载吗？",
                        parent=root,default="no"))
                finally:
                    ready.set()
            root.after(0,prompt)
            ready.wait()
            if not answer or not answer[0]:
                return
            downloading=True
            dest=download(repo,info,Path(sys.executable).parent)
            old = Path(sys.executable)
            if file_hash(dest) != info["sha256"]:
                raise ValueError("下载文件变化")
            previous = file_hash(old)
            def finish():
                if not getattr(sys, "frozen", False) or sys.platform != "win32":
                    notify(f"新版已下载到 {dest}。源码模式不替换解释器。")
                    return
                if messagebox.askyesno("更新已验证",f"现在备份并替换 {old.name}，然后重启吗？\n旧版将保留为同目录的 .bak 文件。选择否可稍后再次检查更新。",parent=root):
                    try:
                        launch(dest, "--cn-install", old.name, previous, info["sha256"])
                    except OSError:
                        notify("无法启动更新，请稍后重试。原程序未改动。")
                        return
                    menu.app_context._on_close()
            root.after(0,finish)
        except Exception as exc:
            if manual or downloading:
                root.after(0,notify,f"更新未完成（{type(exc).__name__}）。请检查网络和目录写入权限。原程序未改动。")
        finally:
            menu.cn_busy=False
    threading.Thread(target=run,daemon=True).start()
