<p align="center">
  <img src="favicon.svg" width="88" height="88" alt="liuyanff 图标">
</p>

<h1 align="center">liuyanff</h1>

<p align="center"><strong>高帧导出 · 画质提升 · 视频补帧</strong><br>一个在本机运行的视频增强工作台</p>

![liuyanff 视频增强工作台](docs/images/workbench.jpg)

liuyanff 把原速导出、标准与 AI 画质提升、RIFE 补帧、片段试处理和同步对比放进同一个工作台。默认导出 60 FPS 的 MP4。下面截图来自隔离演示库和真实处理流程，不包含个人文件。

## 三个工作流

| 高帧导出 | 画质提升 | 视频补帧 |
| :---: | :---: | :---: |
| ![高帧伪装设置](docs/images/frames-settings.png) | ![画质提升设置](docs/images/enhancement-settings.png) | ![视频补帧设置](docs/images/interpolation-settings.png) |
| 默认按原速导出 60 FPS，可改为 30 FPS。截图为旧版伪装模式。 | FFmpeg 标准增强或 Real-ESRGAN AI 超分，可调分辨率、降噪、锐化与色彩。 | RIFE GPU 或 FFmpeg CPU 运动补偿生成中间帧，可选 60 / 120 FPS 并保留音轨。 |

![海岸公路视频的 60 FPS 高帧伪装选片界面](docs/images/high-fps.jpg)

- **原速导出** 使用本机 FFmpeg 按原时间轴采样，输出恒定 60 或 30 FPS 的 H.264 MP4，保留原画面尺寸并对齐偶数像素。首条音轨转为 AAC 48 kHz 立体声，无声视频保持无声。完成前检查编码、帧率、帧数和音视频时长。
- **旧版伪装** 在浏览器中修改 60 / 120 FPS 普通 MP4 的时间字段。它会使视频慢放，声音可能断续或不同步，不建议用于发布。
- **标准画质提升**：FFmpeg Lanczos 放大、降噪、锐化、4 种调色，输出原分辨率 / 1080P / 2K / 4K，横竖屏保持原画面比例。H.264 CRF 18 + AAC，保留源视频帧率。
- **AI 画质提升**：Real-ESRGAN NCNN Vulkan `realesrgan-animevideov3` 在本机 GPU 上逐帧重建 2 倍细节，再调整到所选输出尺寸。AI 模式最长 60 秒，标准模式最长 10 分钟，文件最大 2 GB。
- **视频补帧**：目标帧率需高于源视频。RIFE 会先按平均帧率转为恒定帧率，再用临时磁盘空间逐帧处理；快速运动、遮挡和切镜处可能出现变形。
- **片段试处理** 原速导出、增强或补帧前可选择 3 或 5 秒片段并保留该段音轨，也可用播放器当前位置作为起点。
- **同步对比**：拖动分隔线、同步静音播放或按输出帧率逐帧步进；浏览器无法解码时退回静帧对比。

## 真实处理对比

![AI 画质提升前后同步对比](docs/images/ai-comparison.jpg)

上图是隔离演示片的实际 AI 超分结果，左侧为 512 × 288 原片，右侧为 1920 × 1080 输出。AI 超分不能还原不存在的真实信息，过度增强可能使 HUD、文字或纹理产生伪影。

## 任务中心与运行状态

![liuyanff 任务中心](docs/images/task-center.png)

- 独立的 **[任务中心](http://localhost:4173/history.html)** 提供缩略图、状态统计、文件名搜索、类型筛选、分页、成片回放、参数详情、日志和取消操作。
- 任务会显示排队数量与预计剩余时间；失败或取消后，可查看和复制日志并使用原设置重试。
- 增强或补帧完成后，可将结果带入高帧导出。
- 存储管理显示项目占用和磁盘可用空间，可预览并手动清理 7 天前、30 天前或全部已结束任务，以及没有被保留任务引用的素材。
- 浏览器中只保留最近 20 条高帧伪装记录；关闭原工作台后需重新处理才能下载。

<details>
<summary>查看环境检查界面</summary>

![liuyanff 环境检查](docs/images/environment.png)

</details>

## 启动

Windows 用户可双击 `启动.bat`：启动器会检查 Python、Flask、FFmpeg 和可选 GPU 引擎；缺少 Flask 时可选择安装。启动后打开 http://localhost:4173 ，点击页面顶部的“环境检查”查看安装步骤。Python 需为 3.10 或更高版本。

原速导出、画质提升和补帧需要安装 [FFmpeg](https://ffmpeg.org/download.html)，并将其 `bin` 文件夹加入 PATH。修改 PATH 或安装引擎后，请关闭并重新打开启动器。旧版伪装不需要 FFmpeg。GPU 引擎的文件被检测到不代表显卡或驱动一定兼容。

也可以手动启动：

```bash
python -m pip install -r requirements.txt
python server.py
```

然后打开 http://localhost:4173 。

## 安装 GPU 引擎

```bash
python setup_ai.py
python setup_rife.py
```

安装后重启服务。脚本下载官方 Windows 便携版，不需要安装 PyTorch；运行需要支持 Vulkan 的显卡和较新的驱动。

- Real-ESRGAN：<https://github.com/xinntao/Real-ESRGAN>、<https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan>
- RIFE：<https://github.com/nihui/rife-ncnn-vulkan>

如果已有引擎，可将 exe 与 `models` 文件夹放在 `tools/` 下任意同一目录。模型与引擎的许可见上游仓库。

## 使用说明

**发布前请从未改过时间标记的原片开始。** 在「高帧导出」选 60 FPS，120 FPS 原片会按原速降至 60 FPS。如果需要 30 FPS，直接从同一份原片选择 30 FPS。原速导出不会恢复旧版慢放文件的速度。目标帧率明显高于原片时，请使用「视频补帧」。本机文件校验通过不能保证平台接收或保留帧率。

标准增强、AI 增强和补帧会重新编码。增强模式保持源帧率；可变帧率视频在 AI 模式下按源平均帧率输出。

旧版伪装只在浏览器中处理。原速导出、画质提升和补帧只发送到本机服务。源文件、结果与日志保存在 `.data/`，失败或取消时清理不完整输出和中间帧并保留日志。AI 和 RIFE 页面显示的临时空间为经验估计，实际占用受画面影响。运行时可用空间不足 512 MiB 会停止处理并清理中间文件。

服务仅监听本机，并对 Host、Origin 和跨站请求进行检查；修改 API 请求必须携带同源 Origin。它尚未提供公网或手机访问所需的鉴权、多用户隔离和配额，请勿直接开放到局域网或公网。

界面使用本地 GSAP 3.15.1，遵循系统“减少动态效果”设置。Cortex 生成的山湖插图原稿为 `studio-lake.png`，页面仅加载压缩后的 `studio-lake.webp`。GSAP 本地文件保留了许可声明，详见 <https://gsap.com/standard-license/> 。

## 项目结构

- `index.html`、`script.js` 和 `styles.css` 负责工作台，只跟踪当前任务。`mp4.js` 负责 MP4 时间处理。`motion.js` 提供可选的 GSAP 动效。
- `history.html`、`history.js` 和 `history.css` 负责任务中心。页面可见时，有任务运行约每 3.5 秒刷新一次，空闲时约 30 秒刷新一次，切换到后台会暂停轮询。
- `common.js` 管理请求、文件大小和浏览器记录，按创建时间和 ID 合并本机任务与浏览器记录。两页共用 `theme.css`。
- `server.py` 处理上传、任务队列和输出。`job_query.py` 负责 `GET /api/jobs` 的搜索及分页，支持 `q`、`status`、`type`、`offset`、`limit`。响应的 `counts` 为全局统计，`total` 为筛选后的服务端记录数。直接启动会恢复记录。嵌入其他启动器时，在接收请求前调用一次 `server.restore_jobs()`。
- `docs/images/` 保存 README 展示图，截图均由隔离演示库生成。下一位开发或 AI 可先读 [`DEVELOPMENT_STATUS.md`](DEVELOPMENT_STATUS.md)，其中汇总功能完成度、接口、测试基线、限制和下一步优先级。

## 验证

```bash
node --test tests/mp4.test.cjs tests/common.test.cjs
python -m unittest discover -s tests -v
```

测试覆盖真实 60 / 120 FPS MP4 的帧数、时长、解码与媒体数据、标准增强、AI 与 RIFE 输出、音轨保留、任务取消及重试、接口来源校验、搜索分页和存储清理保护。音频可解码不代表高帧伪装后各播放器都能连续播放或同步。

可选的浏览器测试需要本机 Chrome 和 Python Playwright。先运行上面的 Node 测试生成样片，再运行 `python -m tests.browser_smoke`。测试使用临时目录和独立端口，覆盖选片、试处理、同步对比、翻页、日志和重试。
