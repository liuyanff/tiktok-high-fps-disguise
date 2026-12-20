# liuyanff 开发进度与 AI 交接表

> 给下一位开发或 AI 的速读入口。先看“一页速读”和“下一步”，需要改代码时再查模块、接口与测试。
>
> 核对基线：`407b381`（2026-12-19）。项目是单用户、本机运行的视频工具，品牌名为 **liuyanff**。

## 一页速读

| 领域 | 当前程度 | 已落地能力 | 主要位置 | 下一步 |
| --- | --- | --- | --- | --- |
| 品牌与工作台 | **完成** | liuyanff 名称、新图标、响应式双页导航、浅色绿色视觉、GSAP 动效、减少动态效果适配 | `index.html`、`theme.css`、`styles.css`、`motion.js`、`favicon.svg` | 保持现有视觉语言，按页面增量调整 |
| 高帧导出 | **完成本机验证** | 默认原速 60 FPS，可选 30 FPS。FFmpeg 按原时间轴采样并编码为 H.264，存在音轨时输出 AAC 48 kHz 立体声，检查帧数、时长和编码 | `server.py`、`script.js` | 使用未经变速的原片，平台接收与转码结果仍需实测 |
| 旧版伪装 | **保留** | 浏览器本地处理 60 / 120 FPS（含 59.94 / 119.88），同步修改轨道 timescale 与影片时间字段，拒绝低帧率、分段、多视频轨文件 | `mp4.js`、`script.js` | 会慢放且声音可能异常，不建议发布 |
| 标准画质提升 | **完成** | FFmpeg Lanczos 放大，原画 / 1080P / 2K / 4K，4 种调色、锐化、降噪，H.264 CRF 18 + AAC，最长 10 分钟 | `server.py`、`script.js` | 可增加编码器与码率选项 |
| AI 画质提升 | **完成，单模型** | Real-ESRGAN Vulkan `realesrgan-animevideov3` 固定 2 倍重建，最长 60 秒，支持试处理、进度、取消和失败清理 | `server.py`、`script.js` | 增加模型选择、能力探测与对应磁盘预估 |
| 视频补帧 | **完成** | RIFE Vulkan GPU 或 FFmpeg CPU 运动补偿，输出 60 / 120 FPS，保持原分辨率、时长和音轨 | `server.py`、`script.js` | 继续观察快速运动、遮挡、切镜伪影 |
| 片段试处理与同步对比 | **完成** | 3 / 5 秒片段、播放器当前位置作起点；原片 / 成片预览、同步双视频、拖动分隔线、播放和逐帧步进，失败时退回静帧 | `script.js`、`index.html` | 可变帧率或高负载时的时间定位仍有偏差 |
| 任务队列与生命周期 | **完成** | 单工作线程、最多 4 个活动任务、排队前方数量、粗略 ETA、取消、失败 / 取消日志与重试、重启恢复 | `server.py` | 多任务并行与更准确 ETA 尚未实现 |
| 独立任务中心 | **完成** | 缩略图、状态计数、文件名搜索、类型 / 状态筛选、服务端分页、详情、播放、下载、日志、取消、重试、存储管理 | `history.html`、`history.js`、`history.css`、`common.js`、`job_query.py` | 可继续增加批量操作与设置预设 |
| 存储管理 | **完成，手动触发** | 显示项目占用与磁盘可用空间；预览并清理 7 天前、30 天前或全部已结束任务，可清理无引用素材；两阶段确认与引用保护 | `server.py`、`history.js`、`history.html` | 自动按数量 / 天数 / 低空间清理尚未实现 |
| 本地 API 防护 | **完成，仅本机单用户** | 仅监听 `127.0.0.1`；Host 白名单；拒绝跨站 `Sec-Fetch-Site`；校验 Origin；修改请求必须带同源 Origin | `server.py` | 手机或公网访问前必须先做鉴权，禁止直接绑定 `0.0.0.0` |
| GPU 引擎安装 | **完成** | `setup_ai.py`、`setup_rife.py` 下载 Windows 便携版，启动器与页面环境检查可检测文件 | `setup_ai.py`、`setup_rife.py`、`launcher.py`、`script.js` | 检测到文件不等于显卡 / 驱动兼容，仍需真实任务验证 |
| 文档与展示素材 | **完成** | README 含 8 张真实演示截图；演示在隔离数据目录运行，不包含个人文件 | `README.md`、`docs/images/` | 功能变化后同步更新本表与 README |

状态说明：**完成** 表示代码、界面和自动测试均已落地；**完成，平台需人工复验** 表示文件级测试通过，但外部平台行为无法由本地测试保证；**尚未实现** 表示明确未进入当前代码。

## 评审建议落地对照

| 建议 | 状态 | 说明 |
| --- | --- | --- |
| 修正 AI / RIFE 临时空间预估 | **已落地** | 移除按 `宽 × 高 × FPS × 时长 × 15` 的硬拦截；界面改为经验估算，运行时剩余空间低于 512 MiB 停止并清理中间帧。实际占用仍因画面而异 |
| 修正高帧伪装时间字段不一致 | **已落地** | `mdhd` 缩小 timescale 并保留媒体 ticks；`mvhd`、`tkhd`、`elst` 的影片时间按倍数放大；输出后重新解析并校验 |
| 本地 API Origin / Host 防护 | **已落地** | 见 `server.py:protect_local_api`。测试客户端的 POST 也要带同源 Origin |
| 存储回收与引用保护 | **已落地，手动确认** | 计划 token 120 秒有效；清理前检查任务状态与新素材引用；不自动删除历史 |
| 队列位置、ETA、日志、重试 | **已落地** | `/api/jobs/<id>/logs` 只返回每个日志末尾约 12 KB；重试会新建任务，保留旧任务 |
| 同步双视频与逐帧步进 | **已落地** | 支持增强和补帧结果；浏览器不能解码视频时退回静帧 |
| 独立任务中心页面 | **已落地** | 服务端分页与筛选；浏览器中的高帧伪装记录由 `common.js` 合并展示 |
| 记住设置、常用预设、批量导入 | **尚未实现** | 当前工作台每次加载使用默认设置 |
| AI 模型可选 `realesrgan-x4plus` / `animevideov3` | **尚未实现** | 当前写死 `realesrgan-animevideov3` 和 `-s 2`；`x4plus` 需要 `-s 4` 且临时空间更大 |
| H.265、硬件编码、码率上限 | **尚未实现** | 当前固定 `libx264`、`preset fast`、`crf 18`、`yuv420p`、AAC 192k |
| 10-bit / HDR 源提示 | **尚未实现** | `probe()` 目前只取尺寸、帧率、时长、音轨和旋转，没有读取 `pix_fmt` / `color_transfer` |
| 自动清理策略 | **尚未实现** | 当前只能手动预览并确认清理；不要未经要求自行改成自动删除 |
| 导出 3–5 秒对比片 / GIF | **尚未实现** | 当前支持试处理成片与同步对比，不生成独立对比素材 |
| 发布前平台检查 | **尚未实现** | 尚无时长、帧率、音画同步、平台限制的统一检查报告 |
| 页面美化、GSAP、Cortex 装饰图、README 图库 | **已落地** | 动效遵循 `prefers-reduced-motion`；跑车演示画面由 Cortex 生成并来自真实处理截图 |

## 架构与数据流

```text
浏览器（本机页面）
├─ index.html / script.js / styles.css / motion.js    工作台
├─ history.html / history.js / history.css            任务中心
├─ theme.css / common.js / favicon.svg                公共样式、请求与分页合并、品牌
└─ mp4.js                                            高帧伪装，全程浏览器本地

本机 Flask 服务（127.0.0.1:4173）
├─ server.py                                          上传、队列、FFmpeg、AI/RIFE、存储、恢复
├─ job_query.py                                       搜索、筛选、分页、全局 counts
├─ FFmpeg / ffprobe                                  探测、抽帧、补帧、编码、缩略图
├─ Real-ESRGAN ncnn Vulkan                           AI 超分（可选）
└─ RIFE ncnn Vulkan                                  补帧（可选）

.data/
├─ <source_id>/source.<ext> + source.json + poster.jpg
└─ <job_id>/job.json + ffmpeg.log / ai.log / rife.log
   ├─ 运行中临时目录：frames/、enhanced/
   └─ 成功后：output.mp4、poster.jpg，试处理另有 before.jpg
```

- 高帧伪装不调用本机 API，也不上传视频；完成记录仅以安全元数据保存在 `localStorage`，最多 20 条。
- 原速导出、标准增强、AI 和补帧先 `POST /api/uploads` 保存素材，再 `POST /api/jobs` 创建任务。前端轮询任务接口直到结束。
- 服务使用 `ThreadPoolExecutor(max_workers=1)` 串行执行重任务；同时最多保留 4 个 `queued / running / canceling` 任务。
- `jobs` 是内存字典并用 `RLock` 保护，每个状态变化同时写入 `.data/<job_id>/job.json`。服务重启会把未完成任务标为 `failed`，清理不完整输出并保留日志。
- 临时 `frames/`、`enhanced/` 无论成功、失败或取消都会清理；失败或取消只保留元数据与日志。
- 任务状态：`queued → running → done`，或进入 `canceling → canceled` / `failed`。任务中心把 `canceled` 归入“失败或取消”分组。

## 核心参数契约

`POST /api/jobs` 的常用字段：

| 字段 | 可选值 / 约束 | 说明 |
| --- | --- | --- |
| `source_id` | 32 位十六进制 | 已上传素材 ID |
| `engine` | `export` / `standard` / `ai` / `interpolate` | 原速导出、标准增强、AI 超分、补帧 |
| `resolution` | `source` / `1080` / `1440` / `2160` | 原速导出与补帧固定 `source`，数值表示短边目标像素 |
| `look` | `natural` / `vivid` / `cool` / `warm` | 仅增强模式使用 |
| `strength` | `0..1` | 锐化强度，界面默认 0.45 |
| `denoise` | 布尔值 | 仅增强模式使用 |
| `target_fps` | 原速导出 `30` / `60`，补帧 `60` / `120` | 原速导出允许源平均帧率比目标低最多 0.1 FPS，补帧要求目标高于源帧率 |
| `interpolation_method` | `cpu` / `rife` | 仅补帧 |
| `preview` | 布尔值 | 是否片段试处理 |
| `preview_start` | 秒，`0 ≤ start < duration` | 试处理起点 |
| `preview_seconds` | `3` / `5` | 试处理请求长度，尾部不足时截到片尾 |

输入限制：扩展名 `MP4 / MOV / MKV / WebM / M4V / AVI`；最大 2 GB；标准模式最长 10 分钟；AI 模式最长 60 秒；源视频最高 4K、240 FPS；输出最长边不得超过 7680。

## 主要接口

| 方法与路径 | 作用 | 备注 |
| --- | --- | --- |
| `GET /api/health` | 检测 FFmpeg、AI、RIFE 与可用磁盘 | 不返回真实文件数据 |
| `POST /api/uploads` | 上传并探测源视频、生成缩略图 | 修改请求，必须同源 Origin |
| `GET /api/sources/<sid>` / `/poster` / `/info` | 原片、缩略图、元数据 | 支持 Range 流式播放 |
| `POST /api/jobs` | 创建原速导出 / 增强 / AI / 补帧任务 | 返回 202 和任务对象 |
| `GET /api/jobs` | 搜索、筛选、分页 | 参数 `q`、`status`、`type`、`limit`、`offset`；`counts` 是全局统计，`total` 是筛选后总数 |
| `GET /api/jobs/<jid>` | 查询单任务 | 运行中可能动态附带 `ahead`、`eta_seconds`，不写入 `job.json` |
| `GET /api/jobs/<jid>/logs` | 查看日志末尾 | 合并 `ffmpeg.log`、`ai.log`、`rife.log` |
| `POST /api/jobs/<jid>/retry` | 用原设置创建新任务 | 仅 `failed` / `canceled` 可重试 |
| `POST /api/jobs/<jid>/cancel` | 请求取消 | 运行中进程会被终止 |
| `GET /api/jobs/<jid>/output` / `poster` / `before` | 获取成片、缩略图、试处理原片静帧 | `output?download=1` 触发下载 |
| `GET /api/storage` | 项目占用、磁盘可用 / 总量 | 任务中心约每 30 秒读取 |
| `POST /api/storage/plan` | 生成清理预览 token | `days` 只能为 `0 / 7 / 30`；token 120 秒过期 |
| `POST /api/storage/cleanup` | 执行已确认计划 | 状态或素材引用变化时拒绝并让用户重新预览 |

`GET /api/jobs` 的 `status` 分组为 `all / active / done / failed`，`type` 为 `all / frames / enhance / interpolate`。服务端的 `type=frames` 返回 `engine=export` 的原速导出任务。`common.js` 将浏览器中的旧版伪装记录合并进分页结果和全局计数。

## 模块地图

| 文件 | 职责 | 修改时注意 |
| --- | --- | --- |
| `server.py` | Flask API、上传探测、队列、四种处理管线、日志、重试、存储、启动恢复 | 所有修改请求受 Origin 校验，任务目录必须经过 ID / 路径 / 链接检查 |
| `job_query.py` | 纯函数搜索、筛选、稳定排序、分页、全局计数 | 先筛选再分页；同时间戳按 ID 倒序保证稳定 |
| `mp4.js` | 浏览器端 MP4 box 解析与时间字段改写 | 保持 `mdat` 原样；不要恢复“timescale 与 duration 同时缩小”的旧实现 |
| `script.js` | 工作台选片、设置、上传、轮询、结果、同步对比、存储估算 | 仅旧版伪装用 `Studio.saveFrame`，轮询只跟踪当前任务 |
| `common.js` | `Studio` 公共 API、大小格式化、本地高帧记录、服务端 / 本地分页合并 | 离线只保留安全元数据，不保存 Blob；最多 20 条 |
| `history.js` | 任务中心查询、渲染、详情、日志、重试、取消、清理、自适应轮询 | 活动任务约 3.5 秒刷新，空闲约 30 秒；页面隐藏时暂停 |
| `index.html` / `styles.css` | 工作台结构与专属样式 | 公共变量与组件在 `theme.css` |
| `history.html` / `history.css` | 任务中心结构与专属样式 | 与工作台共用导航、按钮、弹窗基础样式 |
| `motion.js` | GSAP 入场、背景视差、场景暂停与减少动态效果 | 不使用远程脚本，GSAP 在 `gsap.min.js` |
| `launcher.py` / `启动.bat` | Windows 环境检查与启动 | 修改后验证缺少依赖时的提示 |
| `setup_ai.py` / `setup_rife.py` | 安装可选 GPU 便携引擎 | 不假定每台机器都有 Vulkan |
| `tests/` | Node、Python、可选浏览器回归 | 只用隔离临时目录；禁止测试真实 `.data` |
| `docs/images/` | README 展示图 | 仅使用隔离演示数据生成的截图 |

## 测试与当前基线

| 命令 / 测试 | 覆盖范围 | 最近核对 |
| --- | --- | --- |
| `node --test tests/mp4.test.cjs tests/common.test.cjs` | 8 项 MP4 + 5 项 `Studio` 分页 / 本地记录 | **13 / 13 通过**（2026-12-20） |
| `python -m unittest discover -s tests -v` | `test_pipeline.py` 20 项 + `test_job_query.py` 4 项 | **24 / 24 通过**（2026-12-20） |
| `python -m tests.browser_smoke` | Chrome + Python Playwright，含原速试处理、完整导出、同步对比与历史下载，需先运行 Node 测试生成样片 | **通过**（2026-12-20） |

MP4 测试覆盖真实 60、120、59.94、119.88 FPS 的帧数、声明时长、视频与音频包跨度、完整解码、`mdat` 字节不变、文件长度不变、30 FPS / 分段 / 损坏文件拒绝，以及 version-1 64 位时间头和扩展 `moov`。

后端测试覆盖标准 2K 与音轨下载、真实 AI、RIFE GPU 试处理与 120 FPS、CPU 补帧、竖屏尺寸、无声视频、排队与运行中取消、试处理边界、Origin / Host 防护、存储引用保护、日志截断、重试、过期清理 token、清理前新引用、历史分页、恢复时清理临时帧、筛选后的全局计数和启动恢复。

## 下一步优先级

| 优先级 | 任务 | 完成标准 |
| --- | --- | --- |
| **P0** | 真实播放器 / 平台回归原速导出 | 从原片分别导出 60 与 30 FPS，检查时长、音画表现和平台接收情况，记录平台反馈原文 |
| **P1** | AI 模型选择 | 支持至少 `realesrgan-animevideov3`（2×）与 `realesrgan-x4plus`（4×）；安装检测、参数、空间估算和测试随模型变化 |
| **P1** | 编码配置 | 可选 H.264 / H.265、可用硬件编码、CRF / 码率上限；先用当前 FFmpeg 探测能力，不能把不可用编码器显示成可选 |
| **P1** | 10-bit / HDR 提示 | `probe()` 增加像素格式与色彩信息；无法保留 HDR 时在创建任务前明确提示 |
| **P1** | 设置记忆、预设、批量导入 | 刷新后可恢复常用设置；预设可命名；批量队列有逐项状态与失败隔离 |
| **P2** | 自动存储策略 | 必须显式开启、先预览、保留运行中任务与引用素材；这是新需求，不要擅自替换当前手动清理 |
| **P2** | 对比片 / GIF 导出与发布前检查 | 导出 3–5 秒对比素材；检查时长、帧率、音轨、画幅与平台限制并给出报告 |
| **P2** | 手机 / 公网访问 | 先设计鉴权、会话、配额、上传限制与网络边界，再允许非本机监听 |

## 下一位 AI 的约束与易错点

1. **不要把高帧伪装与补帧混为一谈。** 高帧伪装只改时间信息，普通播放器会慢放，音频可能断续或不同步；补帧才会真正生成中间帧。
2. **不要回退高帧时间修复。** 正确关系是缩小媒体轨道 timescale、保持媒体 ticks，并放大 `mvhd` / `tkhd` / `elst` 的影片时间；输出必须重新解析校验。
3. **不要把真实 `.data` 当测试数据。** 测试应 patch `DATA` 到临时目录；不要删除用户记录，也不要把 `.data`、`douyin-promo/` 加入提交。
4. **修改 API 请求需要同源 Origin。** 浏览器同源 fetch 会自动携带；用脚本或测试客户端调用 POST 时要显式设置 `Origin: http://localhost:<port>`。
5. **导入 `server.py` 不会自动恢复真实任务。** 正常执行 `python server.py` 时在 `__main__` 调用 `restore_jobs()`；嵌入式启动器需要在接收请求前主动调用一次。
6. **分页由两层组成。** 服务端返回筛选后的 `jobs`、`total` 和全局 `counts`；浏览器本地高帧记录由 `common.js` 合并。新增筛选条件时两边要一起考虑。
7. **不要直接把服务绑定 `0.0.0.0`。** 当前 Origin / Host 校验只适合本机单用户，不是完整身份认证。
8. **用户已明确把此前“退出后临时空间仍占用”的问题搁置。** 除非用户重新提出，不要围绕它重构清理逻辑或擅自删除历史数据。
9. **演示图必须来自隔离数据。** README 图库不得包含真实用户名、文件路径、任务记录或私人视频画面。

## 新功能完成定义

- 行为变化同步更新 `README.md` 和本文件对应状态表。
- 核心算法、API 或状态机变化必须增加有意义的自动测试；失败路径与取消 / 清理路径要一起验证。
- 涉及界面时，至少检查桌面与窄屏、键盘焦点、空状态、错误状态和 `prefers-reduced-motion`。
- 涉及编码 / AI 引擎时，实际调用当前机器工具确认参数，不以界面文案代替能力探测。
- 提交前运行 `node --test tests/mp4.test.cjs tests/common.test.cjs` 与 `python -m unittest discover -s tests -v`，并确认没有把真实 `.data` 或无关目录加入暂存区。
