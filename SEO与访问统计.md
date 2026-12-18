# SEO 与访问统计

门户是给搜索引擎和客户看的公开页面，所以做了两件事：**让引擎能正确收录**，以及**能看出谁在被访问**。

---

## 一、搜索引擎优化

### 每页都有独立的标题、描述与 canonical

以前全站 `<title>` 都是产品名，现在：

| 页面 | 标题 | canonical |
| --- | --- | --- |
| 门户首页 `/portal` | `企业展厅 · 行业门户` | 门户基地址 `/portal` |
| 分类页 `/portal/c/<slug>` | `智能装备 / 工业机器人 · 企业展厅` | 该分类地址 |
| 3D 展馆漫游 `/portal/tour/<slug>` | `智能装备 / 工业机器人 · 3D 展馆漫游 · 企业展厅` | 该漫游页地址 |
| 解决方案页 `/portal/solution/<id>` | `<名称> · 解决方案 · 企业展厅` | 该解决方案地址 |
| 企业主页 `/portal/company/<id>` | `Acme · 企业展厅` | **企业自有域名优先**（见下） |
| 工作台 / 后台 / 域名 / 流量页 | 各自的标题 | 无 canonical，且 `noindex,nofollow` |

同时输出 Open Graph（`og:title` / `og:description` / `og:url` / `og:site_name` /
**`og:image`** 1200×630 等距分享图）与 Twitter 卡片标签，微信、钉钉里分享会显示正确摘要与封面。
分享图的地址、画面与缓存规则见《行业门户设计》的「分享图（og:image）」。`[server] origin` 配置后
`og:image` 为绝对地址（外链抓取需要绝对地址）；本机未配置时为站内绝对路径。

### canonical 的唯一性（避免重复内容）

同一家企业可能同时能从**门户地址**和**自有域名**访问，搜索引擎会判为重复内容。规则是：

```
已验证的独立域名  >  企业二级域名  >  门户里的企业页地址
```

例如 `acme` 绑定了 `showroom.acme.com`，那么无论从哪个地址打开企业页，canonical 都指向
`https://showroom.acme.com/`。

### 结构化数据（JSON-LD）

| 页面 | 类型 |
| --- | --- |
| 门户首页 | `WebSite`（按分类与解决方案两组 `ItemList`） |
| 分类页 | `CollectionPage` + `ItemList`（企业清单） |
| 3D 展馆漫游页 | `CollectionPage` + `ItemList`（有 3D 展位的企业清单）；分享图沿用所在分类封面 |
| 解决方案页 | `CollectionPage` + `ItemList`（该解决方案下的企业清单） |
| 企业主页 | `Organization`（名称、简介、电话、官网 `sameAs`、三级地区地址）+ `ItemList`（展厅清单） |

加了结构化数据后，搜索结果有机会出现企业名称、简介、地区这类富摘要。

> CSP 仍是 `script-src 'self'`；JSON-LD 是数据块（`type="application/ld+json"`）不是可执行脚本，
> 不受 `script-src` 限制，搜索引擎能正常读取。

### robots.txt 按域名区分

程序按请求的域名生成不同的 robots：

- **规范地址（工作台）**：`Disallow: /` —— 后台整站不收录。
- **门户 / 企业域名**：`Allow: /`，同时挡住后台与接口（`/library`、`/quota`、`/domain`、`/stats`、
  `/portal-admin`、`/scene/`、`/assets/`、`/media/`、`/portal/assets/`、`/portal/tour.js`、`/portal-*`），并给出 `Sitemap:` 行。

搜索/筛选结果页（带 `?q=` 等参数）自动加 `noindex,follow`，避免被收录成一堆重复页面。

### sitemap.xml

`/sitemap.xml` 动态生成，列出**门户首页、全部分类、有 3D 展位的分类漫游页、解决方案专题页、已发布到门户的企业、已公开展厅**，
并带 `changefreq` 与 `priority`。解决方案页与 3D 漫游页只收录**至少有一家合格公开企业**的（漫游页的企业还必须开通
`tour` 套餐功能）；未公开的企业、未发布的展厅与没有企业的页面不会出现，空态漫游页为 `noindex,follow`。
单个文件上限 20000 条（`seo.MAX_URLS`），超出部分先不列。

### 两个已知边界

1. **展厅页（`/portal/hall/<id>`）是 3D 引擎页**，可索引文字少。真正承载内容的是**企业主页**
   （`Organization` + 展厅清单）。展厅页仍列进 sitemap，因为它带着展厅名称与返回门户的链接。
2. **分享图是按页面生成的封面，不是可任意裁剪的企业相册**。企业 Logo 已接入；
   如果以后要“企业自定义封面”，可在企业资料里加封面字段，优先于自动生成的等距图。

---

## 二、访问统计

### 记什么、不记什么

| 记 | 不记 |
| --- | --- |
| 哪一天、哪一类页面、哪一个对象、看多少次 | IP、User-Agent、完整 URL、Cookie、登录用户 |

表结构就是 `portal_views(day, kind, target, hits)`，一天一行一类一对象。**爬虫按 User-Agent 过滤**
（`bot` / `spider` / `crawl` / `curl` / `headless` 等），免得刚被收录数字就被抓高。数据保留 400 天，启动时自动清理。

统计只覆盖**公开门户页面**：门户首页、分类页、3D 展馆漫游页、解决方案页、**Logo 墙**、企业主页、展厅。工作台里的操作不计入。

### 两个看板

- **平台管理员**：平台管理 →「行业门户配置」页底部 →「访问统计（门户）」
  —— 七个类别（`portal` / `category` / `tour` / `solution` / `company` / `hall` / `wall`）7 天 / 30 天合计，
  以及分类、3D 漫游、解决方案、企业、展厅各自的前 10 名（显示名称，不是编号）。
- **企业管理员**：工作台 →「更多」→「门户域名与流量」→「查看门户流量」（`/stats`）
  —— 自己企业的 30 天总量、企业主页与各展厅的浏览数、最近 14 天明细。**只能看到自己的数据。**

### 性能与扩展

每次页面浏览会写一条 upsert，**写入在响应写完之后提交**，所以对访客是瞬时的，
但严格来说计数是「最终一致」：客户端拿到响应时，这一笔不一定已经可见（秒级内一定落库）。
SQLite 是单写入者，所以高并发下写会排队（连接超时 5 秒）。
目前的量级（十几二十人同时在线）完全够用；如果门户流量涨到每秒很多次，再改成
「内存计数 + 定时批量落库」，数据模型不用动。

---

## 三、怎么验证

```powershell
# 本机：SEO 与统计的自动化测试
python -m unittest test_workbench.SeoTest test_workbench.MetricsTest test_workbench.MetricsModelTest -v
```

```bash
# 服务器上（换成你的域名）
curl -s https://3d.abc.com/robots.txt | head -5          # 工作台：Disallow: /
curl -s https://abc.com/robots.txt | tail -3             # 门户：Sitemap 行
curl -s https://abc.com/sitemap.xml | head -20           # 列出的公开地址
curl -s https://abc.com/portal/c/<分类> | grep -o '<title>[^<]*'      # 独立标题
curl -s https://abc.com/portal/company/1 | grep -o '"@type":"[A-Za-z]*"'  # Organization 等

# 提交给搜索引擎
#   百度搜索资源平台 / Google Search Console → 提交 https://abc.com/sitemap.xml
```

### 上线后的建议动作

1. 把 `sitemap.xml` 提交到百度搜索资源平台与 Google Search Console。
2. 用「网址检查 / URL 检查」看企业主页能否抓到 `Organization` 结构化数据。
3. 观察 1～2 周：门户首页 → 分类 → 企业主页 → 展厅 的浏览漏斗（看板里就能看出来），
   据此决定要不要做「封面图」「企业视频」这类内容增强。
