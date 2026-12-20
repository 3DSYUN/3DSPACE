# 贡献指南 / Contributing

感谢你愿意一起把这个 3D 展厅 / 行业门户 / 素材市场做得更好。请按下面的约定提交。

## 一、先签 CLA（必须）

对外贡献需要签署 [CLA.md](CLA.md)。**首次提交 PR** 时，在 PR 描述里写：

```
I have read the CLA Document and I hereby sign the CLA
```

维护者会把签署记录追加到 `CLA-signatures.md`，之后你的后续 PR 不必重复签。

## 二、开发约定

- **技术栈**：后端只用 Python 标准库 + Pillow（**不引入 Web 框架**）；前端 3D 运行时在 `runtime/scene.html`（three.js r160 + 插件，构建好的单文件）。
- **不通常入库**：数据库（`*.sqlite3`）、备份、密钥/许可证、客户样张、`dist/` 打包产物、`config/showroom.ini`（只提交 `.example`）。
- **改动要带测试**：新功能请补测试；提交前跑全量：
  ```bash
  python -m unittest discover     # 目标：全绿（当前 122 项）
  node --test                     # JS，需在 Windows 上跑（用到 runtime/scene.html）
  ```
- **改 `runtime/scene.html` / `scene.py` / `v3_render.js` / `workbench.py` 后要重启服务**（`scene.runtime()` 有缓存）。
- **编辑器用 UTF-8 / LF 或 CRLF 均可**，但**不要用 PowerShell `Set-Content` 重写大文件**（会改写编码，把文件弄坏）。
- **提交信息**：一句话说清“改了什么 + 为什么”，中英不限；一次提交尽量只做一件事。

## 三、提 PR

1. Fork → 建分支（如 `fix/minimap-arrow`）；
2. 提交改动 + 测试；确保 `python -m unittest` 与 `node --test` 全绿；
3. PR 描述里写：**做了什么、验证方式（命令/截图）、关联 issue**；
4. 如果动了第三方素材，说明来源与许可（须与 Apache-2.0 兼容）。

## 四、报 Bug / 提需求

请附：版本（`/health` 或 `BUILD_ID`）、部署方式（本机/域名/离线包）、设备与浏览器、复现步骤、期望结果、截图或控制台报错。

## 五、行为准则

- 尊重不同角色（平台管理员、企业管理员、会员、素材提供者、外部设计者）；
- 不提交含他人隐私或未授权素材的内容；
- 关于安全（登录、上传、域名验证、离线包完整性）的改动请**先私下告知维护者**再公开。
