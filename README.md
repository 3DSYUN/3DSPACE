# 3DSPACE · 企业数字展厅 / Enterprise Showroom Platform

> 一套可自部署、可多租户、可离线交付的 **3D 数字展厅 + 行业门户 + 素材市场** 平台。
> A self-hostable, multi-tenant, offline-capable platform for **3D showrooms, industry portals and an asset marketplace**.

许可 **Apache-2.0**；对外贡献需签署 **CLA**（见 [CLA.md](CLA.md)）。
License **Apache-2.0**; contributions require a signed **CLA** ([CLA.md](CLA.md)).

> 🌐 在线预览 Demo / Live demo：**https://www.3ds.yun** —— 行业门户（`www.3ds.yun`）、企业独立站（`<企业简称>.3ds.yun`）、素材市场（`market.3ds.yun`）。http 一律 301 跳到 https。

---

## 一、这是什么 / What it is

企业把自己的产品放进一个 **Web 3D 展厅**，观众无需下载客户端即可漫游、看展品、听讲解；平台侧提供**行业门户**聚合所有企业展厅，并提供**素材市场**让第三方提供者上传模型、企业与个人按授权下载复用。后端只用 **Python 标准库 + Pillow**（零 Web 框架、零 Node 运行时），数据落在单个 SQLite，**一台小服务器即可承载多租户**，还支持**离线包**（把某个展厅打包成可双击运行的本地文件）。

Tenants publish their products in a **Web 3D showroom** that visitors can walk through in a browser — no client install. The platform adds an **industry portal** aggregating all published showrooms and an **asset marketplace** where external providers upload models that enterprises download under licence. The backend is **pure Python (stdlib + Pillow)** with a single SQLite file, so **one small server hosts many tenants**; a showroom can also be exported as an **offline package** that runs locally with a double click.

## 二、截图 / Screenshots

| 3D 展厅（桌面） | 3D 展厅（手机） |
| --- | --- |
| ![展厅 · 桌面](docs/img/hall-desktop.jpg) | ![展厅 · 手机](docs/img/hall-phone.jpg) |

| 素材市场（一行 4 个，窄屏自适应） | 条目详情（左预览 · 右信息） |
| --- | --- |
| ![素材市场](docs/img/market-home.jpg) | ![条目详情](docs/img/market-item.jpg) |

| 单件展示：地面 + 旋转舞台 + 展品 | 后台（平台/企业，宽框架） |
| --- | --- |
| ![单件展示](docs/img/market-model-3d.jpg) | ![后台](docs/img/backend.jpg) |

| 漫游小地图（红色定位三角） | 离线包（本机运行） |
| --- | --- |
| ![漫游](docs/img/roam-map.jpg) | ![离线包](docs/img/offline-package.jpg) |

## 三、价值 / Why it matters

- **对企业**：不用买 3D 引擎、不用做客户端。产品换图、换模型、换材质、换灯光都在浏览器里完成；一键“发布”即上线，还带**发布历史与回退**。
- **对行业**：门户把分散的企业展厅聚成一条“云上展馆街”，匿名可逛、可搜、可按地区/分类筛选。
- **对生态**：**素材市场**让外部 3D 提供者（独立注册的「素材提供者」会员）把模型、墙壁、人物、材质上架，企业按授权下载进自己的“背包”复用 —— **模型可以一直被共享与迭代**。
- **对交付**：单文件 SQLite + 离线包，内网/展会现场无网也能跑；许可证与套餐（配额、功能开关）同源可查。
- **对性能**：手机端 2× 分辨率 + MSAA、程序化材质（不增加下载体积）、按设备分级；单件展示只加载“地面 + 转台 + 展品”。

## 四、使用说明 / Getting started

```bash
# 1) 依赖：Python 3.10+（只需 Pillow，用于素材与图标处理）
pip install pillow

# 2) 启动（默认 http://127.0.0.1:8092）
python workbench.py

# 3) 首次部署：创建平台管理员
python maintenance.py create-platform-admin <登录名>

# 4) 自检
python -m unittest discover      # Python
node --test                      # JS（需在 Windows 上跑，用到 runtime/scene.html）

# 5) 打离线一体包（给无网现场用：解压后双击 Start.cmd 即可）
python tools/build_offline_package.py --version v4.1.1
```

常用参数：`--data-dir`（数据目录）、`--port` / `--host`、`--origin http://你的域名`（对外地址）、`--no-browser`（服务器上不弹浏览器）、`--https-origin`（反向代理下启用 Secure Cookie）。

部署要点：Nginx/宝塔反向代理 → 后端只监听 `127.0.0.1`；多域名时配置 `[server] base_domain`，则 `<企业简称>.<根域>` 是企业的独立站、`www.<根域>` 是行业门户、**`market.<根域>` 是素材市场**（`*.根域` 一条 DNS 记录即可覆盖）。

**域名怎么来（不用手工配代码）**：
- **自动分配二级域名**：给企业设一个「企业简称」（slug），立刻得到 `<简称>.<根域>` 的独立站（门户里成为一条企业展馆；简称有保留字校验、唯一性校验）。
- **绑定独立域名**：企业想用自己的域名（如 `showroom.acme.com`）时，在「门户域名」页填入该域名 → 系统给出一个验证令牌，把令牌放到 `https://该域名/.well-known/showroom-verify.txt` → 点「验证」（内置 DNS 公网解析检查 + 拒绝跳转的 SSRF 防护）→ 通过后该域名即指向这家企业，并纳入同一套登录/缓存/统计。
- 平台侧还能一键检查二级域名与独立域名的解析与可访问性（DNS + `/health` 探测），结果记录在案。

完整配置见 [config/showroom.ini.example](config/showroom.ini.example) 与 [deploy/](deploy)；**升级线上**用 `sudo bash deploy/upgrade.sh`（先备份数据、再同参数重跑安装、最后自检，数据目录原样保留）。宝塔等面板环境另加一步：把 [deploy/bt-https-redirect.conf](deploy/bt-https-redirect.conf) 放进该站点的 `extension/<站点名>/` 目录（面板不会覆盖它），即可让 http 一律 301 到 https。

> **升级后请核对套餐功能开关**（`/market/admin` → 套餐）：新版本可能新增功能项（例如 `market_download`），而升级**不会**改写既有套餐的功能列表（以免覆盖你在后台做过的调整）。

### 素材市场与社区共享 / Marketplace & community

1. 外部设计者/工作室在 `market.<根域>/join` **自助注册「素材提供者」会员**（独立账号，不属于任何企业）；
2. 平台在「市场后台」**审核通过**后，提供者即可上传素材、上架条目（**先审后公开**）；
3. 企业登录后把条目**下载进自己的素材库/背包**（计入套餐空间配额、按企业隔离），直接用在自家展厅；
4. 条目支持 **免费 / 需授权（白名单）** 两种授权；每个条目都有**独立的 3D 预览页**（可拖动、旋转舞台）；
5. 企业下载后可 **1–5 星评分**（一企一票、可改）；市场支持**关键词检索**与**按热门 / 评分 / 最新 / 标题排序**。

## 五、版本与迭代 / Versions

- **V4.0（基线，tag `v4.0.0`）**：门户 / 多域名 / 企业展厅 / 材质与灯光 / 数字人导购 / 离线包 / 后台。
- **V4.1（tag `v4.1.0` / `v4.1.1`）**：素材市场（提供者注册+审核+上架、企业下载与背包、单件 3D 展示、套餐联动），以及**授权白名单**、**从市场放入展厅**、**版本迭代提醒**、**评分与检索排序**、**基础库「默认玻璃」**（均已实现）。
- **V4.2（当前，tag `v4.2.0`）**：**全站中英双语**（界面 + 平台数据 + 企业自产内容 + 3D 运行时面板/数字人弹窗/漫游说明）+ **企业申请加入**（匿名申请，平台审核开通并写入资料与联系人）+ 内页调宽、头部品牌（平台总 Logo / 企业自己的 Logo）、片头页图标式 Logo、Logo 墙自适应、Windows 编码与「回复早于提交」竞态修复。
- **V4.3（进行中）**：**积分管理**（企业与市场提供者的积分钱包：离线打包 / 下载市场模型 / 增值服务扣点，平台可调配额与单价）+ **一端控多端演示**（手机或 iPad 控制、客户用电视/手机/电脑的浏览器跟随同步，3 次免费体验后按积分计费）。

> 迭代方式：每个版本打 tag，用 `tools/build_offline_package.py` 重建离线包（产物在 `dist/`，不打进仓库），并保持 **132 项 Python + 7 项 JS 自动化测试全绿**（GitHub Actions 每次推送/PR 都跑）。

## 六、目录结构 / Layout

```
workbench.py  portal.py  market.py  scene.py  library.py   # 服务端（路由 / 门户 / 市场 / 3D 页面 / 素材）
bases.py  plans.py  domains.py  tts.py  package.py          # 基础库 / 套餐 / 域名 / 在线语音 / 离线包
ui.py  i18n.py  metrics.py  maintenance.py                  # 界面 / 中英切换 / 统计 / 运维
runtime/scene.html  runtime/ktx2|hdri|rocketbox|fonts       # 3D 运行时与随包资源
tools/build_offline_package.py  tools/issue-license.py      # 离线打包 / 许可证签发工具
deploy/  config/                                            # 部署脚本与配置示例
docs/img/                                                   # README 截图
```

> 截图来源：全部由**本项目真实页面**经无头浏览器截取（原始图在 `dist/formal-shot/`，README 用的是压缩后的 `docs/img/`）。
> 维护者：[@3DSYUN](https://github.com/3DSYUN) · 欢迎 PR（需先签 [CLA.md](CLA.md)）。

## 七、许可与贡献 / License & contribution

- **代码许可：Apache License 2.0**（见 [LICENSE](LICENSE)）—— 可商用、可修改、可再分发，需保留版权与许可声明、标注修改，并提供相应专利授权。
- **贡献者许可：CLA**（见 [CLA.md](CLA.md)）—— 提交 PR 前需签署，你**保留自己贡献的版权**，同时授予项目方使用、修改、再许可（含 Apache-2.0 分发）的权利，并提供专利授权。流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。
- **第三方**：three.js（MIT）、Microsoft Rocketbox 数字人模型与动作（MIT）、Khronos KTX2/Basis 解码器、文泉驿微米黑字体（Apache-2.0 等）。详见 [ATTRIBUTIONS.md](ATTRIBUTIONS.md)。

---

## English

**3DSPACE** is a self-hostable platform for **3D digital showrooms**, an **industry portal** and an **asset marketplace**, built with **nothing but the Python standard library plus Pillow**, one SQLite database and a browser-based 3D runtime.

**Value**

- Tenants build and publish a walkable Web 3D showroom in the browser: layout, products, materials, lighting and a digital guide — with publish history and rollback, no client software.
- The portal aggregates published showrooms into a browsable, searchable industry “exhibition street”.
- The **marketplace** lets external, independently registered *asset providers* publish models (shapes, walls, characters, materials) that enterprises download into their own library/backpack under a licence — so **models can be shared and iterated across the community**.
- Deployment is small: one SQLite file, optional multi-domain routing (`tenant.domain` = the tenant's own site, `www.domain` = portal, `market.domain` = marketplace) and an **offline package** for on-site use without a network. **Subdomains are assigned automatically** from a tenant slug, and a **custom domain** is bound by dropping a one-line verification token at the domain root — the platform checks DNS and reachability for you.

**Getting started**

```bash
pip install pillow
python workbench.py                          # http://127.0.0.1:8092
python maintenance.py create-platform-admin <login>
python -m unittest discover && node --test   # tests
python tools/build_offline_package.py        # offline package (unzip, run Start.cmd)
```

Options: `--data-dir`, `--port/--host`, `--origin http://your-domain`, `--no-browser`, `--https-origin`. See [config/showroom.ini.example](config/showroom.ini.example) and [deploy/](deploy); upgrade a live server with `sudo bash deploy/upgrade.sh` (backs up data, re-runs the installer with the same parameters, then health-checks).

> 🌐 Live demo: **https://www.3ds.yun** — portal (`www.3ds.yun`), marketplace (`market.3ds.yun`) and tenant sites (`<slug>.3ds.yun`); plain http is redirected to https. Behind 宝塔/other panels, add [deploy/bt-https-redirect.conf](deploy/bt-https-redirect.conf) to the per-site extension directory (the panel never overwrites it).
> After an upgrade, re-check each plan’s feature switches (`/market/admin`): a new release may introduce features (e.g. `market_download`) but the upgrade deliberately **will not** rewrite existing plan feature lists, so that your own edits are never overwritten.

**Marketplace & community**

1. External creators self-register as **asset providers** at `market.<domain>/join` (a separate account type, not tied to any enterprise).
2. After **platform review**, they upload files and publish items (review before public).
3. Enterprises sign in and **download items into their own library/backpack** (quota accounted, tenant-isolated) to use in their showroom.
4. Every item has its own **3D preview page** (drag to look around, rotating platform) and either a free or whitelist-authorised licence.
5. Whitelist management for authorised items, “put into showroom” straight from the market, a new-version notice with one-click update, **1–5 star ratings from enterprises that downloaded an item**, plus **keyword search and sorting by popular / rating / newest / title** are all in place.

**Versions** — V4.0 baseline (`v4.0.0`): portal, multi-domain, showrooms, materials/lighting, digital guide, offline package, admin. V4.1 (`v4.1.0`/`v4.1.1`): the marketplace plus white lists, market-to-showroom placement, version notices, ratings and search, and a **platform-default showcase glass** in the base library. V4.2 (`v4.2.0`): **full bilingual UI and data**, **enterprise applications** (public form, platform review, activation with profile and contact), wider inner pages, header branding (platform logo everywhere, the tenant’s own logo on their own site/backend), an icon-sized intro logo, an adaptive logo wall, plus Windows-encoding and reply-before-commit race fixes. V4.3 (in progress): a **points wallet** for enterprises and providers (offline packages, marketplace downloads and value-added services consume points) and **one-screen-drives-many** presentations (phone/iPad controls, any browser on the client’s TV/phone/laptop follows, three free trials then charged in points). Each release gets a tag, a rebuilt offline package and a green test suite (GitHub Actions runs both suites on every push and pull request).

**License** — Apache-2.0 for the code; a **CLA** is required for contributions (you keep the copyright of your contribution while granting the project the rights it needs, including Apache-2.0 redistribution). Third-party notices: three.js (MIT), Microsoft Rocketbox avatars/animations (MIT), Khronos KTX2/Basis, WenQuanYi Micro Hei font — see [ATTRIBUTIONS.md](ATTRIBUTIONS.md).
