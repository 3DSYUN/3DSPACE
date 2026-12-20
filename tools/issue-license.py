"""发证方工具：生成密钥对、签发和校验离线许可证。

**这个脚本只在你（软件提供方）自己的机器上运行，不要放到客户服务器上。**
客户服务器只需要配置公钥（config 的 [license] public_key），私钥永远不要交出去。

用法：
  python tools/issue-license.py keygen --out-seed vendor-private.key
  python tools/issue-license.py issue --seed vendor-private.key \
         --customer "示例科技有限公司" --plan pro --days 365 --max-companies 20 --out customer.license
  python tools/issue-license.py verify --public <公钥> --license customer.license
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

# Windows 控制台的默认编码可能是 cp1252 / cp936：先把标准输出切成 UTF-8，
# 否则打印中文（本工具的提示信息）会直接抛 UnicodeEncodeError。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ed25519  # noqa: E402
import license as licensing  # noqa: E402


def keygen(args):
    seed = ed25519.create_seed()
    public = ed25519.publickey(seed)
    print("私钥种子（hex，务必保密并离线保存）：")
    print(seed.hex())
    print()
    print("公钥（填到客户端的 config [license] public_key，或环境变量 SHOWROOM_LICENSE_PUBLIC_KEY）：")
    print(licensing.b64encode(public))
    if args.out_seed:
        path = Path(args.out_seed)
        path.write_text(seed.hex() + "\n", encoding="utf-8")
        print()
        print(f"私钥已写入 {path}：请把它移出代码仓库，不要提交到 Git。")
    if args.out_public:
        path = Path(args.out_public)
        path.write_text(licensing.b64encode(public) + "\n", encoding="utf-8")
        print(f"公钥已写入 {path}")


def issue(args):
    seed = bytes.fromhex(Path(args.seed).read_text(encoding="utf-8").strip())
    if len(seed) != 32:
        raise SystemExit("私钥种子必须是 64 位十六进制（32 字节）。")
    expires = args.expires
    if not expires and args.days:
        expires = (datetime.date.today() + datetime.timedelta(days=args.days)).isoformat()
    payload = {"v": 1, "customer": args.customer, "plan": args.plan, "expires": expires,
               "max_companies": args.max_companies, "issued": datetime.date.today().isoformat()}
    if args.note:
        payload["note"] = args.note
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    token = licensing.b64encode(body) + "." + licensing.b64encode(ed25519.sign(body, seed))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).write_text(token + "\n", encoding="utf-8")
        print(f"\n许可证已写入 {args.out}")
        print("在客户端用：python maintenance.py license set " + args.out)
    else:
        print("\n许可证令牌：")
        print(token)


def verify(args):
    token = Path(args.license).read_text(encoding="utf-8").strip()
    public = args.public
    if not public and args.public_file:
        public = Path(args.public_file).read_text(encoding="utf-8").strip()
    if not public:
        raise SystemExit("请提供公钥：--public-file 公钥文件（推荐）或 --public=公钥。")
    data = licensing.verify(token, public)
    left = licensing.days_left(data.get("expires"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print("状态：", "有效" if left is None or left >= 0 else "已过期",
          "· 剩余天数：", "不限" if left is None else left)


def main():
    parser = argparse.ArgumentParser(description="离线许可证签发工具（仅发证方使用）")
    sub = parser.add_subparsers(dest="action", required=True)

    g = sub.add_parser("keygen", help="生成一对密钥")
    g.add_argument("--out-seed", help="把私钥种子写入文件（务必保密）")
    g.add_argument("--out-public", help="把公钥写入文件（交给客户端配置）")
    g.set_defaults(func=keygen)

    i = sub.add_parser("issue", help="签发许可证")
    i.add_argument("--seed", required=True, help="私钥种子文件")
    i.add_argument("--customer", required=True)
    i.add_argument("--plan", default="pro", help="版本名，例如 trial/basic/pro/ultimate")
    i.add_argument("--days", type=int, default=365, help="有效期天数（与 --expires 二选一）")
    i.add_argument("--expires", help="到期日 YYYY-MM-DD；留空则按 --days 计算；都不给表示长期")
    i.add_argument("--max-companies", type=int, default=0, help="企业数量上限；0 表示不限制")
    i.add_argument("--note")
    i.add_argument("--out", help="写入许可证文件")
    i.set_defaults(func=issue)

    v = sub.add_parser("verify", help="校验许可证")
    v.add_argument("--public", help="公钥（base64url 或 hex）；以 - 开头时请写成 --public=值")
    v.add_argument("--public-file", help="公钥文件（推荐，避免首字符歧义）")
    v.add_argument("--license", required=True)
    v.set_defaults(func=verify)

    args = parser.parse_args()
    try:
        args.func(args)
    except licensing.LicenseError as exc:
        sys.exit(f"校验失败：{exc}")


if __name__ == "__main__":
    main()
