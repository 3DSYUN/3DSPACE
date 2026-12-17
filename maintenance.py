"""Local operator commands. Never replace a live database or expose backups via HTTP."""
import argparse
from contextlib import closing
import hashlib
import getpass
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

import workbench as w
import license


def verify(db):
    tables={r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    required={"users","companies","sessions","halls","hall_state","templates","grants","placements",
              "media","media_groups","memberships","quotas","releases","operations"}
    if not required<=tables:
        raise ValueError("不是第四阶段数据库；缺少表："+", ".join(sorted(required-tables)))
    if db.execute("pragma integrity_check").fetchall()!=[("ok",)] or db.execute("pragma foreign_key_check").fetchone():
        raise ValueError("数据库结构或外键损坏")
    if db.execute("""select 1 from placements p join halls h on h.id=p.hall join media m on m.id=p.asset
                     where h.company!=m.company or (p.version not in ('live','draft') and not exists
                     (select 1 from releases r where r.hall=p.hall and p.version='v'||r.id))""").fetchone():
        raise ValueError("素材引用与企业或历史版本不匹配")
    for mid,size,expected in db.execute("select id,size,sha from media"):
        # blobopen() needs Python 3.11+; length() + substr() verify the same bytes on 3.10.
        stored=db.execute("select length(data) from media where id=?",(mid,)).fetchone()[0]
        digest=hashlib.sha256()
        for block in w.library.read_blob(db,mid,0,stored or 0):
            digest.update(block)
        if stored!=size or digest.hexdigest()!=expected:
            raise ValueError(f"素材 {mid} 长度或 SHA-256 校验失败")
    return {t:db.execute(f"select count(*) from {t}").fetchone()[0] for t in ("companies","halls","releases","media")}

def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)

def copy_verified(source,destination):
    source,destination=Path(source).resolve(),Path(destination).resolve()
    if destination.exists() or source==destination:
        raise FileExistsError("目标已存在；为避免覆盖，必须选择新文件")
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix=".showroom-copy-",dir=destination.parent) as temp:
        stage=Path(temp)/"copy.db"
        with closing(readonly(source)) as src,closing(sqlite3.connect(stage)) as dest:
            src.backup(dest)
            dest.execute("pragma journal_mode=delete")
            counts=verify(dest)
            dest.execute("delete from sessions")
            dest.commit()
        # Publish only a fully verified, closed SQLite file. Never overwrite another job.
        # Hard links are unavailable on exFAT and some network/cloud volumes (WinError 1),
        # so fall back to a plain copy: the file is already verified and still unpublished.
        try:
            os.link(stage,destination)
        except OSError:
            shutil.copyfile(stage,destination)
    return counts

def deployment_check():
    w.scene.runtime()
    root=w.scene.RUNTIME
    with (root/"hdri"/"manifest.json").open(encoding="utf-8") as f:
        presets=json.load(f)["items"]
    required=[w.ROOT/"architecture.js",w.ROOT/"v3_render.js",w.ROOT/"library.js",w.ROOT/"standard.json",root/"ktx2"/"addons"/"libs"/"basis"/"scene-worker.js",
              root/"ktx2"/"addons"/"libs"/"basis"/"basis_transcoder.wasm"]
    required.extend(root/"rocketbox"/"web"/f"business-{gender}-01.glb" for gender in ("male","female"))
    for tiers in presets.values():
        required.extend(root/"hdri"/tiers[t] for t in ("desktop","tablet","mobile"))
    for file in required:
        if not file.is_file() or file.stat().st_size==0:
            raise ValueError(f"缺少运行资源：{file}")
    return len(required)

def main():
    parser=argparse.ArgumentParser(description="Showroom V2 本机运维")
    parser.add_argument("--data-dir",type=Path,help="数据目录；默认取 SHOWROOM_DATA_DIR，否则为本机默认目录")
    sub=parser.add_subparsers(dest="action",required=True)
    b=sub.add_parser("backup"); b.add_argument("output",type=Path); b.add_argument("--source",type=Path)
    r=sub.add_parser("restore"); r.add_argument("backup",type=Path); r.add_argument("new_directory",type=Path)
    c=sub.add_parser("check"); c.add_argument("--database",type=Path)
    reset=sub.add_parser("reset-platform-password",help="由本机数据库运维人员重置平台管理员密码")
    reset.add_argument("login"); reset.add_argument("--database",type=Path)
    first=sub.add_parser("create-platform-admin",help="首次部署：创建平台管理员（仅当尚无平台管理员时）")
    first.add_argument("login"); first.add_argument("--database",type=Path)
    first.add_argument("--password-stdin",action="store_true",help="从标准输入读取密码，避免密码出现在命令行")
    lic=sub.add_parser("license",help="查看/安装/移除离线许可证")
    lic.add_argument("op",choices=("show","set","remove"))
    lic.add_argument("file",nargs="?",type=Path)
    lic.add_argument("--database",type=Path)
    args=parser.parse_args()
    if args.data_dir:
        w.DB=args.data_dir.resolve()/"workbench.sqlite3"
    if args.action=="create-platform-admin":
        path=args.database or w.DB
        if not path.is_file():
            w.DB=path
            w.initialize()
        if args.password_stdin:
            pwd=sys.stdin.readline().rstrip("\r\n")
        else:
            pwd=getpass.getpass("管理员密码（至少 12 位）：")
            if pwd!=getpass.getpass("再次输入："):
                raise ValueError("两次密码不同")
        with closing(sqlite3.connect(path)) as db,db:
            if db.execute("select 1 from users where role='platform'").fetchone():
                raise ValueError("已存在平台管理员；如需重置密码请使用 reset-platform-password")
            w.add_user(db,args.login,pwd,"platform")
            w.releases.audit(db,None,"本机运维","创建平台管理员",args.login)
        print("平台管理员已创建：",args.login,"→",path.resolve())
    elif args.action=="reset-platform-password":
        path=args.database or w.DB
        if not path.is_file():
            raise FileNotFoundError(path)
        pwd=getpass.getpass("新密码（至少 12 位）：")
        if pwd!=getpass.getpass("再次输入："):
            raise ValueError("两次密码不同")
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True)) as db,db:
            row=db.execute("select id from users where login=? and role='platform'",(args.login,)).fetchone()
            if not row:
                raise ValueError("指定账号不是平台管理员")
            db.execute("update users set password=? where id=?",(w.password_hash(pwd),row[0]))
            db.execute("delete from sessions where user=?",(row[0],))
            w.releases.audit(db,None,"本机运维","重置平台密码",args.login)
        print("密码已更新；原会话已注销。")
    elif args.action=="license":
        path=args.database or w.DB
        if not path.is_file():
            raise FileNotFoundError(path)
        if args.op=="set":
            if not args.file:
                raise ValueError("请提供许可证文件：maintenance.py license set <文件>")
            token=args.file.read_text(encoding="utf-8").strip()
            if not token:
                raise ValueError("许可证文件为空。")
            license.verify(token,w.LICENSE_PUBLIC_KEY)
        with closing(sqlite3.connect(path)) as db,db:
            license.migrate(db)
            if args.op=="show":
                state=license.status(db,w.LICENSE_PUBLIC_KEY,w.LICENSE_FILE)
                print("状态：",state["message"])
                for key,label in (("customer","客户"),("plan","版本"),("expires","到期"),
                                  ("days","剩余天数"),("max_companies","企业上限"),("source","来源")):
                    if state.get(key) not in (None,""):
                        print(f"  {label}：{state[key]}")
            elif args.op=="set":
                license.store_token(db,token)
                print("许可证已安装：",args.file)
            else:
                license.store_token(db,"")
                print("许可证已移除；当前不限制。")
    elif args.action=="check":
        print("运行资源检查通过：",deployment_check())
        if args.database:
            with closing(readonly(args.database)) as db:
                db.execute("begin")
                print("数据库校验通过：",verify(db))
    elif args.action=="backup":
        print("备份完成（会话已清除）：",copy_verified(args.source or w.DB,args.output),args.output.resolve())
    else:
        if args.new_directory.exists() and any(args.new_directory.iterdir()):
            raise ValueError("恢复目录必须为空，不允许覆盖现有数据库")
        db=args.new_directory/"workbench.sqlite3"
        print("恢复完成：",copy_verified(args.backup,db),db.resolve())

if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,sqlite3.Error,w.Notice) as exc:
        sys.exit(f"操作失败：{exc}")
