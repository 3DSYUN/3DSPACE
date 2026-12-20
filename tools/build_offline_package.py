#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建「离线一体包」：把仓库里运行所需的文件打成 dist/showroom-<版本>-<日期>.tar.gz。

用法
----
    python tools/build_offline_package.py                     # 版本 v4.1，日期=今天
    python tools/build_offline_package.py --version v4.1.1 --date 20261220
    python tools/build_offline_package.py --list              # 只看会打包哪些文件

包内结构是 ``showroom/<仓库文件…>``：解压后进入该目录，双击 ``Start.cmd``
（或执行 ``python workbench.py``）即可在本机跑起一个展厅，无需联网。

只打包 **git 跟踪的文件**（所以不会把临时报告、日志、构建产物混进去），并排除：
测试、CI 配置、README 截图、开发机同步脚本，以及许可/贡献文件。
"""
import argparse
import datetime
import hashlib
import pathlib
import subprocess
import sys
import tarfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXCLUDE_DIRS = (".github/", "docs/", "sync/")
EXCLUDE_FILES = ("LICENSE", "CLA.md", "CONTRIBUTING.md", "ATTRIBUTIONS.md")


def tracked_files():
    """git 跟踪的文件（关掉 core.quotepath，避免中文文件名被转义成 \\3xx）。"""
    out = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files", "-z"],
                         cwd=str(ROOT), capture_output=True)
    if out.returncode != 0:
        raise SystemExit("git ls-files 失败：\n" + out.stderr.decode("utf-8", "replace"))
    return sorted(x for x in out.stdout.decode("utf-8").split("\0") if x)


def wanted(path):
    if any(path.startswith(d) for d in EXCLUDE_DIRS):
        return False
    if path in EXCLUDE_FILES:
        return False
    name = path.rsplit("/", 1)[-1]
    if name.startswith("test_") and name.endswith((".py", ".js")):
        return False
    return True


def files():
    return [p for p in tracked_files() if wanted(p)]


def main():
    ap = argparse.ArgumentParser(description="构建离线一体包")
    ap.add_argument("--version", default="v4.1", help="版本号（默认 v4.1）")
    ap.add_argument("--date", default=datetime.date.today().strftime("%Y%m%d"), help="日期后缀（默认今天）")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="输出目录（默认 dist/）")
    ap.add_argument("--root", default="showroom", help="包内顶层目录名")
    ap.add_argument("--list", action="store_true", help="只列出会打包的文件")
    args = ap.parse_args()

    members = files()
    if args.list:
        print(f"共 {len(members)} 个文件：")
        for p in members:
            print("  ", p)
        return 0

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"showroom-{args.version}-{args.date}.tar.gz"

    # 取一次提交时间：让同一份代码在不同机器上打出的包尽量一致。
    stamp = subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=str(ROOT),
                           capture_output=True).stdout.strip()
    mtime = int(stamp) if stamp.isdigit() else int(datetime.datetime.now().timestamp())

    with tarfile.open(target, "w:gz", format=tarfile.PAX_FORMAT) as tar:
        for rel in members:
            info = tar.gettarinfo(str(ROOT / rel), arcname=f"{args.root}/{rel}")
            info.mtime = mtime
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            with open(ROOT / rel, "rb") as fh:
                tar.addfile(info, fh)

    size = target.stat().st_size
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"已生成 {target}")
    print(f"  文件 {len(members)} 个 | {size / 1044 / 1024:.1f} MiB ({size} bytes)")
    print(f"  sha256 {digest}")
    print("  解压后进入目录，双击 Start.cmd（或 python workbench.py）即可离线使用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
