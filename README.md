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
- **V4.2（tag `v4.2.0`）**：**全站中英双语**（界面 + 平台数据 + 企业自产内容 + 3D 运行时面板/数字人弹窗/漫游说明）+ **企业申请加入**（匿名申请，平台审核开通并写入资料与联系人）+ 内页调宽、头部品牌（平台总 Logo / 企业自己的 Logo）、片头页图标式 Logo、Logo 墙自适应、Windows 编码与「回复早于提交」竞态修复。
- **V4.3（tag `v4.3.0`）**：**积分管理** + **一端控多端演示**。积分：企业与素材提供者的积分钱包（`point_services` 价目 / `point_accounts` 钱包 / `point_log` 流水；新开通赠送起始积分；平台后台「积分管理」可改单价与手动发放/扣除；企业后台「`/points` 积分与明细」看余额与流水）；扣点场景＝**离线打包下载**、**首次下载市场素材**（重新下载/版本更新不再扣）、**素材提供者收益**（条目被首次下载）、**一端控多端演示超出免费次数**，单价填 0 即免费、余额不足直接拒绝。一端控多端：企业管理员在「`/present`」选线上展厅**开始演示**（生成 6 位同步码），在「`/present/control/<码>`」用手机/iPad 自由讲解；把客户链接「`/present/view/<码>`」发给客户（**匿名打开、只读、禁止操作**，电视/手机/电脑浏览器皆可，不装任何软件）；3D 运行时新增外部机位接口 `window.ShowroomCam`（`get`/`set`/`lock`/`release`，客户端**每帧连续插值**跟随，顺滑不跳帧）用于机位同步；**数字人的行走、转向、动作与大小（缩放）也同步给客户端**（副屏数字人跟着走、跟着讲，位置与缩放平滑补间）；**客户页默认沉浸式铺满**、隐藏所有提示与按钮（数字人本体保留），点顶部小胶囊进真全屏；每家企业**前 3 次免费**，之后按积分计费；`/portal/scene/<码>` 提供只读线上场景（放在 `/portal/` 下是为了让引擎的相对资源 `../assets/…` 落到 `/portal/assets/…`，数字人模型、HDRI、KTX2 解码器才能加载）。控制端顶栏有「复制客户链接」「全屏」「自由控制」：数字人导览接管相机后，点一下 3D 画面或点「自由控制」即可交还普通视角继续自己讲；控制端与客户端横屏都会自动沉浸式铺满（有全屏 API 的浏览器点「全屏」即真全屏）。`

- **V4.4（tag `v4.4.0` / `v4.4.1`）**：**企业管理与资源市场增强** + **手机端体验修复**。企业申请加入支持手机号必填/登录、审核通过初始密码 123456，企业登录后展示申请注册的基础信息；高级模板新建展厅按积分扣费；企业管理员可编辑手机号；资源市场支持直接上传源文件/封面并上架 WVGL 新 PBR 模型与基础模型；修复市场模型 3D 预览；优化 WVGL 展厅海报/模型/视频体积并恢复视频音轨；手机端新增手动横屏图标；客户端新增视频声音开关；数字人讲解启用在线语音并增加手机端首次触摸音频解锁；门户 WVGL 分类修正为非常规水利用。V4.4.1 修复手机端手动横屏后摇杆/触摸坐标方向问题。
- **V4.5（tag `v4.5.0`）**：**电视机多频道**。后台「布置素材」可为 D4 屏幕挂接多个视频频道（第 1 个为片头）；浏览器端电视画面下方出现 `⇄` 小图标切换频道；访客距离电视 5 米内自动播放，离开立即暂停，3 分钟内不回来自动复位到第 1 个片头视频。
- **V4.6（tag `v4.6.0`）**：**门户 3D 首页与 3D 展馆漫游升级**。首页总览默认显示与效果图一致的画面（分类标签、进入展馆卡片、悬停高亮都对应到图上建筑；拖动/缩放/漫游后平滑切入可自由操作的 3D 园区，园区换写实贴图）；3D 展馆漫游静态部件按材质合批（每帧绘制调用约 443→约 60）、假倒影替代整场景倒影、渲染分辨率按帧耗时自适应（电脑 1.5 倍 / 手机 1.25 倍，最低 0.75 倍）；总览效果图盖住画面时暂停 3D 渲染；修复英文模式下上传 Logo / 首字方块 `KeyError` 导致展位招牌与 Logo 墙不显示的问题。
- **V4.6.1（tag `v4.6.1`）**：**3D 漫游摇杆更透明、更流畅**。摇杆底座改为半透明径向渐变（去掉耗性能的 `backdrop-filter` 背景模糊）、整体默认半透明，松手约 4 秒无操作自动淡到 20% 不挡画面，按住时恢复清晰；拖动时缓存摇杆位置、摇杆帽改用 GPU 合成层 `translate3d`，避免每次移动都重算布局。
- **V4.6.2（tag `v4.6.2`）**：**栏目内页 Logo 可点击回首页**。门户分类、解决方案、Logo 墙、3D 展馆漫游、企业页等内页顶部的品牌 Logo 包成返回 `/portal` 首页的链接（悬停变淡、键盘可聚焦，企业独立站自动回到企业主页）；后台/工作台标题栏不受影响。
- **V4.6.3（tag `v4.6.3`）**：**客户只读态点击只保留有内容的对象**。门户展厅等只读页面点击前台、墙体、地面、绿植、沙发等非媒体对象不再弹出「环绕查看 聚焦」面板、不再画选中轮廓或飞镜头；仅保留有画面/模型/视频的展品与屏幕的点击响应（图片墙、海报、灯箱、Logo 墙、沙盘、3D 模型、电视机等），编辑/工作台功能不变。
- **V4.6.4（tag `v4.6.4`）**：**漫游模式去掉走近物体提示条**。第一人称漫游走近展品、墙面等物体时不再弹出带名称与「走近 / 查看」按钮的提示条；仍可直接点击物体走近或查看，漫游设置、摇杆等其他操作不变。
- **V4.6.5（tag `v4.6.5`）**：**静态展台上的展品不再自转**。仅保留 C4 旋转展台靠展台自身转动；方形展台、圆形展台、玻璃展柜等静态展台上的展品保持静止，编辑面板不再提供「自动旋转」开关。
- **V4.7（tag `v4.7.0`）**：**玻璃展柜旋转配置 + 客户导购显示名称 + 旧资源报错修复**。C3 玻璃展柜部件配置新增「展品旋转」属性，可设为旋转或静止（方形/圆形展台保持静止，C4 旋转展台照常转动）；客户导购展品列表优先显示后台填写的「显示名称」（如「H5无人飞机 - 玻璃展柜」），名称加粗强调、后面的设备类型小 2 号且颜色变淡；点击编辑区部件新增「显示名称」输入框，随配置自动保存并发布；编辑区忽略旧配置中已不存在的 `case1`–`case10` 资源并清理残留，不再报 `Cannot read properties of undefined (reading 'apply')`。
- **V4.7.1（tag `v4.7.1`）**：**导购展项与场景点击联动 + 讲解标题直接作为显示名称**。在编辑区点击 C1–C4 / D1–D4 物体时，数字导购「展品 / 海报 / 屏幕讲解」中的「选择展项」自动切换到该物体；取消单独的物体重命名，客户导购列表直接引用该物体的讲解标题作为主名称（无标题时回退设备名），后接小 2 号、颜色变淡的设备类型；同时修复讲解标题未随配置保存/发布的问题。
- **V4.7.2（tag `v4.7.2`）**：**沙盘归入展示位**。F6 沙盘并入「展示位」分类，同时纳入数字导购展品列表、讲解「选择展项」与点击联动、自动导览路线与漫游点击；没有讲解标题时回退显示「沙盘」，设置讲解标题后按「标题 - 沙盘」格式显示。
- **V4.7.3（当前，tag `v4.7.3`）**：**节水产业门户营销推广 PPT 与生成脚本**。新增《节水产业门户-营销推广与宣传片脚本》PPT 及生成脚本 `tools/build_water_portal_ppt.py`（仅文档与工具，无运行时功能改动）。

> 迭代方式：每个版本打 tag，用 `tools/build_offline_package.py` 重建离线包（产物在 `dist/`，不打进仓库），并保持 **150 项 Python + 9 项 JS 自动化测试全绿**（GitHub Actions 每次推送/PR 都跑）。

## 六、目录结构 / Layout

```
workbench.py  portal.py  market.py  scene.py  library.py   # 服务端（路由 / 门户 / 市场 / 3D 页面 / 素材）
bases.py  plans.py  domains.py  tts.py  package.py          # 基础库 / 套餐 / 域名 / 在线语音 / 离线包
ui.py  i18n.py  metrics.py  maintenance.py                  # 界面 / 中英切换 / 统计 / 运维
points.py  present.py                                       # 积分钱包 / 一端控多端演示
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

**Versions** — V4.0 baseline (`v4.0.0`): portal, multi-domain, showrooms, materials/lighting, digital guide, offline package, admin. V4.1 (`v4.1.0`/`v4.1.1`): the marketplace plus white lists, market-to-showroom placement, version notices, ratings and search, and a **platform-default showcase glass** in the base library. V4.2 (`v4.2.0`): **full bilingual UI and data**, **enterprise applications** (public form, platform review, activation with profile and contact), wider inner pages, header branding (platform logo everywhere, the tenant’s own logo on their own site/backend), an icon-sized intro logo, an adaptive logo wall, plus Windows-encoding and reply-before-commit race fixes. V4.3 (`v4.3.0`): a **points wallet** for enterprises and providers (`point_services` price list, `point_accounts` balance, `point_log` history; enterprises get starting points; the platform admin can change prices and grant/deduct; the tenant sees balance and history under `/points`) consumed by offline package downloads, the **first** download of a marketplace item (re-downloads/updates are free), **provider rewards**, and one-screen-drives-many demos past the free trials; a price of 0 makes a service free and an insufficient balance is refused outright. **One-screen-drives-many**: the admin starts a demo from `/present` on a published showroom (a 6-digit sync code is issued), presents from `/present/control/<code>` on a phone/iPad, and shares the customer link `/present/view/<code>` (open anonymously, read-only, controls disabled, works on a TV/phone/laptop browser with no software installed); the 3D runtime exposes a `window.ShowroomCam` camera API (`get`/`set`/`lock`/`release`) that the customer follows with **per-frame continuous interpolation** (smooth, no stepping); the **digital guide's walk, turn, motion and size are synced too**, its position and scale smoothly tweened on the customer side; the customer page is immersive by default with all hints hidden (the avatar itself stays) and a small top pill enters a real full screen; the first three demos per company are free, then they are charged in points; `/portal/scene/<code>` serves the read-only live scene (kept under /portal/ so the engine's relative `../assets/…` resolves to `/portal/assets/…`, which is what loads the digital-guide model, the HDRI and the KTX2 decoder). The control bar offers **Copy customer link**, **Fullscreen** and **Free control**: after the digital-guide tour takes over the camera, a tap on the 3D view (or the Free control button) hands the ordinary orbit view back so you can keep presenting yourself; both the control and the customer page go immersive-fullscreen automatically in landscape, and Fullscreen is a real full screen on browsers that allow it. The **digital guide's walk, turn and motion are synced to the customer too** (the avatar on the second screen walks and narrates along, its pose smoothed client-side), and the **customer page is immersive by default** with every hint and button hidden (the avatar itself stays); tapping the small pill at the top enters a real full screen. V4.4 (`v4.4.0`/`v4.4.1`): enterprise onboarding polish, advanced-template points charging, enterprise phone editing, enterprise registration info on login, marketplace direct upload and WVGL model listings, fixed 3D preview, optimized showroom assets with restored video audio, mobile manual landscape toggle, client video sound switch, online voice narration with mobile audio unlock, and corrected portal category placement. V4.5 (`v4.5.0`): TV multi-channel — the editor's resource panel can attach ordered video channels to D4 screens (first channel is the title/intro), visitors get a small ⇄ switch button on the TV frame, playback starts within 5 m, pauses when leaving, and resets to the first channel after 3 minutes away. V4.6 (`v4.6.0`): **portal 3D homepage and 3D pavilion tour upgrade** — the homepage overview shows the rendered hero image (category labels, "enter pavilion" cards and hover highlights mapped onto the buildings; dragging/zooming/roaming fades into the live 3D campus with realistic textures); the 3D pavilion tour batches static parts by material (~443 → ~60 draw calls per frame), replaces full-scene floor reflections with gradient decals, adapts render resolution to frame time (desktop 1.5× / mobile 1.25×, down to 0.75×), and pauses 3D rendering while the full overview image covers the canvas; the English-mode `KeyError` in the logo endpoint (uploaded logos and monogram blocks missing on signs and the logo wall) is fixed. V4.6.1 (`v4.6.1`): **lighter, smoother roam joystick** — the base uses a translucent radial gradient (the costly `backdrop-filter` blur is gone) and sits at half opacity, fades to 20% after ~4 s without input so it stays out of the view, and returns to clarity while held; the joystick rect is cached during a drag and the knob moves on a GPU-composited `translate3d` layer. V4.6.2 (`v4.6.2`): **brand logo on portal inner pages links back to the homepage** — the header logo on category, solution, Logo wall, 3D tour and company pages wraps `/portal` (tenant domains redirect to the enterprise home page); workbench/editor headers are unchanged. V4.6.3 (`v4.6.3`): **customer read-only clicks only respond to media** — in portal/read-only halls, tapping the reception desk, walls, floor, plants, sofas and other non-media objects no longer opens the orbit/focus panel, draws the selection outline or flies the camera; only exhibits with images/models/videos and screens keep click handling (image walls, posters, lightboxes, logo walls, the sand table, 3D models and TVs), while editor/workbench behaviour is unchanged. V4.6.4 (`v4.6.4`): **roam mode approach prompt removed** — walking close to objects in first-person roam no longer pops up the object name bar with the "approach / view" buttons; clicking objects still walks toward or views them, and roam settings, joystick and other controls are unchanged. V4.6.5 (`v4.6.5`): **exhibits on static stands no longer spin** — only the C4 rotating stand turns via the stand itself; exhibits on square stands, round stands and glass showcases stay still, and the editor panel no longer offers the auto-rotate toggle. V4.7 (`v4.7.0`): **glass showcase spin option, customer display names, stale-resource error fix** — the C3 glass showcase part now has an exhibit-rotation property (rotate or static; square/round stands stay still and the C4 turntable keeps turning); the digital guide's exhibit list shows a customizable display name first (e.g. "H5 drone - glass showcase") with the name emphasised and the device type 2px smaller and lighter; clicking a part in the editor adds an editable display-name field saved and published with the config; stale `case1`–`case10` resources from old configs are ignored and cleaned up instead of raising `Cannot read properties of undefined (reading 'apply')`. V4.7.1 (`v4.7.1`): **guide item selection follows scene clicks; tour title becomes the display name** — clicking a C1–C4 / D1–D4 object in the editor switches the digital guide's "选择展项" selector to that object; the separate object rename is dropped, and the customer guide list now uses the object's tour title as the main name (falling back to the device name when empty) followed by the smaller, lighter device type; the tour notes are now saved and published with the config. V4.7.2 (`v4.7.2`): **sand table counts as a display position** — the F6 sand table moves into the display-position category and joins the digital guide exhibit list, tour-note selector and click sync, guided tour route and roam clicks; without a tour title it falls back to "沙盘", and with one it shows as "title - 沙盘". V4.7.3 (`v4.7.3`, current): **water-saving industry portal marketing PPT and builder script** — added the water-saving portal marketing/promo-script deck and its generator `tools/build_water_portal_ppt.py` under `docs/` and `tools/` (documentation and tooling only, no runtime changes). Each release gets a tag, a rebuilt offline package and a green test suite (GitHub Actions runs both suites on every push and pull request).

**License** — Apache-2.0 for the code; a **CLA** is required for contributions (you keep the copyright of your contribution while granting the project the rights it needs, including Apache-2.0 redistribution). Third-party notices: three.js (MIT), Microsoft Rocketbox avatars/animations (MIT), Khronos KTX2/Basis, WenQuanYi Micro Hei font — see [ATTRIBUTIONS.md](ATTRIBUTIONS.md).
