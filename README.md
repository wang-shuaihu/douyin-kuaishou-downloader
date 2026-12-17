# 视频批量下载器（抖音 + 快手）

一个带图形界面的批量下载工具，把 **抖音** 和 **快手** 两套下载器整合到同一个窗口里。填好作者主页或作品链接，点一下「保存并下载」即可在后台静默下载，进度实时显示在界面里。

> 支持 Windows / Linux / macOS。视频自动命名（抖音默认 `{date}_{title}_{id}`，快手 `{create_time}_{work_id}`），直接放在 `作者名` 目录下，**不为每个视频单独建文件夹**。默认选取源站能提供的最高画质。

---

## 功能特性

| 功能 | 抖音 | 快手 |
| --- | --- | --- |
| 作者主页批量下载 | ✅ | ✅ |
| 单作品链接下载 | ✅ | ✅ |
| 扫码登录（免手动复制 Cookie） | ✅ | ✅ |
| 后台静默下载 + 实时日志 | ✅ | ✅ |
| 断点续传（已下载自动跳过） | ✅ | ✅ |
| 内置限流 / 失败重试 | ✅ | ✅ |
| 自定义下载目录 | ✅ | ✅ |

- **统一 GUI**：两个标签页切换平台，共用一套「下载地址 / 作品链接 / 保存并下载」操作。
- **登录简单**：点【扫码登录】用手机 App 扫码即可，Cookie 自动保存，无需去浏览器 F12 复制。
- **失败有诊断**：登录失效会提示重新扫码；被平台限流会提示稍后重试，不再笼统报「Cookie 错误」。
- **最高画质**：底层会按码率/分辨率挑选源站提供的最优清晰度（源站没有的清晰度无法凭空生成）。
- **真正一键**：缺 Python / Node.js 会自动装，缺依赖会自动补，装完自动打开界面；网络慢自动切国内镜像。

---

## 一、安装

### 环境要求

| 依赖 | 版本 | 用途 |
| --- | --- | --- |
| Python | 3.10+ | 抖音下载器 / 扫码登录 / GUI |
| Python tkinter | 随 Python 附带 | 图形界面（Linux 需单独装，见下） |
| Node.js | 18+ | 快手下载器 |

### Windows（推荐，真正一键）

1. 把本仓库下载/解压到任意目录，例如 `D:\视频下载器`。
2. **双击 `install.bat`，然后等它自动完成即可**——脚本会自动：
   - 检查 Python 3.10+ / Node.js 18+，缺失时调用系统自带的 `winget` 自动安装（无需手动去官网下载；弹出权限确认时点「是」）；
   - 创建虚拟环境、安装 Python 依赖、下载扫码登录用的 Chromium、安装快手驱动依赖；
   - 从示例生成默认配置；
   - **安装完成后自动打开图形界面**。
3. 也可以直接双击 **`视频下载器GUI.bat`**：如果检测到环境没装好/不完整，它会自动先执行安装再启动；以后每次双击就直接进界面。

> - 网络慢或下载失败时，脚本会自动切换清华 PyPI 镜像、阿里云镜像、npmmirror（npm / Playwright）重试。重复运行安全、不会重复下载。
> - 如果电脑开着代理 / VPN 但代理已失效或握手超时，脚本会自动检测并忽略系统代理，改用直连 + 国内镜像逐个重试，无需手动改设置。
> - 机器太旧没有 `winget` 或自动安装失败时，脚本会打开官网下载页；手动装好 Python（务必勾选 `Add Python to PATH`）和 Node.js 后，再双击一次 `install.bat` 即可。
> - 界面顶部如果显示某项「缺失」，点旁边的【一键修复环境】按钮即可，无需重开程序。

### Linux / macOS

```bash
bash install.sh
```

脚本会自动检测并补齐环境：缺少 Python 3.10+ / venv / tkinter / Node.js 18+ 时，会通过系统包管理器（apt / dnf / yum / pacman / zypper / brew）自动安装（可能需要输入系统密码）；随后安装全部依赖、Chromium、快手驱动并生成配置，**完成后自动启动图形界面**。

- 以后启动直接运行 `bash run_gui.sh`；若环境不完整它会自动重新执行安装。
- 纯命令行/无桌面环境时，安装完会提示在桌面环境里运行 `bash run_gui.sh`。
- 扫码登录不需要终端交互：浏览器里登录成功后会自动保存 Cookie 并关闭窗口。

### 手动安装（可选）

如果一键脚本在你的环境里不适用，可手动执行：

```bash
# Python 环境与依赖
python -m venv douyin-downloader/.venv
douyin-downloader/.venv/bin/python -m pip install -r douyin-downloader/requirements.txt
douyin-downloader/.venv/bin/python -m pip install "playwright>=1.40.0"
douyin-downloader/.venv/bin/python -m playwright install chromium

# 快手驱动依赖
cd ks-polydl && npm install

# 生成默认配置
cp douyin-downloader/config.example.yml douyin-downloader/config.yml
cp config/kuaishou.example.yaml config/kuaishou.yaml
```

---

## 二、使用

1. 双击 `视频下载器GUI.bat`（Linux/macOS：`bash run_gui.sh`）。
2. 切到 **抖音** 或 **快手** 标签页。
3. 填写：
   - **下载地址**：默认分别是 `~/抖音`、`~/快手`（用户目录下，首次运行自动展开为绝对路径），也可改成任意目录，例如 `D:\抖音` 或 `/home/me/抖音`（程序会自动创建目录）；
   - **作品链接**：每行一个，支持作者主页链接和单个作品链接。
4. （可选）点【扫码登录】：在弹出的浏览器里用手机 App 扫码，登录成功后会自动检测并保存 Cookie；浏览器窗口会保持打开（可继续使用，也可手动关闭，关闭不影响已保存的登录态），不需要操作命令行窗口，也不会弹出命令行窗口。
   - 下载作者主页批量作品时通常需要登录；单作品链接有时可免登录。
5. 点【保存并下载】，进度会实时显示在下方日志区。
6. 下载完成后文件位于：`下载地址\作者名\`。已存在的文件会自动跳过，可随时中断重跑。

### 链接格式示例

```
# 抖音作者主页
https://www.douyin.com/user/MS4wLjABAAAA...

# 快手作者主页
https://www.kuaishou.com/profile/3xswdyjqyfv56km

# 单作品链接也支持（抖音 / 快手短视频链接）
```

### 命令行菜单（可选）

Windows 下双击 `视频下载器.bat` 会打开一个文本菜单，可用于快速修改两个平台的下载地址；下载本体仍建议使用 GUI。

---

## 三、常见问题

**Q：安装时报 `ProxyError`、`SSL: UNEXPECTED_EOF_WHILE_READING` 或 `Could not find a version ... (from versions: none)`？**  
A：这是本地代理 / VPN 不稳定（代理握手超时或断开）导致 pip 下载失败。新版安装脚本会自动检测不可用代理并忽略它，改用直连 + 清华 / 阿里云镜像重试，重新运行 `install.bat`（或 `bash install.sh`）即可；若仍失败，请先关闭系统代理 / VPN（或更换节点）后再试。

**Q：界面顶部显示「缺失」怎么办？**  
A：直接点界面顶部的【一键修复环境】按钮，等待安装窗口跑完会自动刷新。也可以重新双击 `install.bat`（或 `bash install.sh`）补齐。若显示 `Node.js:缺失`，安装脚本会自动尝试用 winget 安装并补装快手驱动。

**Q：提示「登录态失效 / 请先扫码登录」？**  
A：点对应标签页的【扫码登录】，在弹出的浏览器里用手机 App 扫码即可，登录成功后程序会自动保存 Cookie，并让浏览器窗口保持打开（可继续使用或手动关闭，关闭不影响已保存的登录态），无需按回车。Cookie 过期是正常现象，重新扫一次即可。

**Q：快手下载提示「服务器异常，稍后重试 / 操作太快了」？**  
A：这是快手触发了限流（短时间请求过多），**不是 Cookie 失效，也不用重新扫码**。程序会自动退避重试；若仍失败，等 10–30 分钟或换个时间段再点下载即可。已下载的文件会保留并自动跳过。

**Q：快手提示「触发风控验证码」？**  
A：说明当前网络/账号被平台风控。稍后再试，或换网络环境，必要时先在浏览器里完成一次验证。

**Q：扫码登录点击后没有反应？**  
A：多半是扫码用的 Chromium 没装好：点界面顶部【一键修复环境】或重新运行 `install.bat` / `bash install.sh` 会自动补装（也可手动在 `douyin-downloader` 目录执行 `python -m playwright install chromium`）。若浏览器已弹出但登录后界面仍显示未登录，请看程序目录的 `dy_login.log` / `ks_login.log`（或重新点一次扫码登录），并在浏览器里确认已真正登录再等待 2–3 秒——脚本检测到登录会话后会立即自动保存。

**Q：下载的视频没有声音 / 画质不是 1080p？**  
A：画质取决于源站实际提供的最高档位；本工具会选最优档，但无法生成源站没有的清晰度。声音异常多为源作品本身无音轨。

**Q：能下载私密 / 付费 / 需要权限的内容吗？**  
A：不能。本工具只能下载登录账号有权访问的公开内容。

---

## 四、目录结构

```
.
├── video_gui.py               # 图形界面主程序（跨平台）
├── 视频下载器GUI.bat           # Windows GUI 启动器
├── run_gui.sh                 # Linux/macOS GUI 启动器
├── install.bat / install.ps1  # Windows 一键安装（自动装 Python/Node、装完自动启动）
├── install.sh                 # Linux/macOS 一键安装（自动补系统包、装完自动启动）
├── 视频下载器.bat / download_hub.ps1  # Windows 文本菜单（可选）
├── config/                    # 快手配置（kuaishou.yaml 不会入库）
│   └── kuaishou.example.yaml
├── tools/ks_cookie_fetcher.py # 快手扫码登录
├── douyin-downloader/         # 抖音下载器（MIT，独立子项目）
├── ks-polydl/                 # 快手下载驱动（Node.js + polydl）
├── LICENSE                    # 本项目 MIT 许可证
└── README.md
```

---

## 五、安全与隐私

- Cookie 只保存在**本地**配置文件里（`.cookies.json`、`config/kuaishou.yaml`），不会上传到任何服务器；这些文件已加入 `.gitignore`，**请勿提交或分享**。
- 首次使用请先运行安装脚本生成配置；本仓库不包含任何人的登录态。
- 扫码登录使用浏览器自动化，仅在本机读取 Cookie。

---

## 六、许可证

本项目自身代码采用 **MIT License**（见 [LICENSE](LICENSE)）。集成的第三方组件：

- [douyin-downloader](https://github.com/jiji262/douyin-downloader) — MIT
- [polydl](https://github.com/Everless321/PolyDL) — MIT

各组件的原始许可证文件随代码保留在其子目录中。旧版 `KS-Downloader/`（GPL-3.0）已从本项目移除依赖并在 `.gitignore` 中排除，避免许可证冲突。

---

## 七、免责声明

- 本项目仅用于**个人学习与研究**，请遵守抖音、快手等平台的服务条款与相关法律法规。
- 下载内容可能受版权保护，请勿用于商业用途或侵犯他人合法权益；因使用本工具产生的任何责任由使用者自行承担。
- 本项目与抖音、快手及其运营公司**无任何关联**，也不代表其立场。
- 工具按「原样」提供，不附带任何明示或暗示的保证；使用风险自负。
