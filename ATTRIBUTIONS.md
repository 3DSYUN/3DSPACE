# 第三方组件与许可 / Third-party notices

本项目代码按 **Apache-2.0** 分发；随包使用的第三方资源如下。**素材市场里由「素材提供者」上传的条目，其权利与许可由该提供者负责**，不属于本项目的许可范围。

## 随 `runtime/` 分发的资源 / Bundled assets

| 组件 | 位置 | 上游许可 |
| --- | --- | --- |
| **three.js r160**（含 OrbitControls、GLTFLoader、GLTFExporter、DRACOLoader、KTX2Loader、MeshoptDecoder、RoomEnvironment、EffectComposer、UnrealBloomPass、OutputPass 等插件） | `runtime/ktx2/build/three.module.js`、`runtime/scene.html` 内的合并运行时 | MIT |
| **Microsoft Rocketbox** 数字人模型与动作片段（`business-female-01.glb`、`business-male-01.glb`、`rocketbox-anims-*.glb`） | `runtime/rocketbox/` | MIT（Microsoft Rocketbox，见 `runtime/rocketbox/anim/LICENSE-ROCKETBOX.md`、`CREDITS.md`） |
| **Khronos / Basis Universal** KTX2 解码链路（`KTX2Loader.js`、`basis_transcoder.js/.wasm`、`scene-worker.js`、`ktx-parse.module.js`、`zstddec.module.js`、`WorkerPool.js`） | `runtime/ktx2/addons/` | MIT / Apache-2.0（以各文件头部声明为准） |
| **Poly Haven HDRI 环境贴图**（lebombo、studio_small_09、photo_studio_01、modern_buildings_2） | `runtime/hdri/` | CC0 |
| **文泉驿微米黑**字体（中文界面与贴图文字） | `runtime/fonts/wqy-microhei.ttc` | 文泉驿字体授权（类 Apache-2.0） |
| **ed25519** 参考实现（离线许可证签名校验） | `ed25519.py` | 公开领域参考实现（D. J. Bernstein 等） |

## 运行时依赖（不随包分发，需自行安装）

| 组件 | 用途 | 许可 |
| --- | --- | --- |
| **Pillow** | 图片解码/缩放、图标与素材处理 | MIT-CMU |
| **edge-tts**（可选） | 数字人导购的「在线语音」引擎 | GPL-3.0（仅作为可选外部依赖，未随包分发；不启用则不影响本项目许可） |

## 商标 / Trademarks

仓库与界面中出现的第三方名称（three.js、Microsoft、Khronos、Poly Haven、文泉驿等）仅用于**说明来源**，其商标归各自所有者。

## 图片 / Screenshots

`docs/img/` 下的截图由本项目界面生成，随本项目许可（Apache-2.0）；其中演示用的企业名称、Logo、海报与产品图片均为**虚构示例**，不涉及真实企业资产。
