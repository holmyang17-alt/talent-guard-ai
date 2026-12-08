# Talent Guard AI · MacBook 现场演示说明书

> 适用：FTEC5660 poster session（12 月 8 日），用笔记本做 demo，不放 slides。
> 目标：从「打开电脑」到「屏幕上出现证据链」不超过 **60 秒**，单案例 **0.3–0.6 秒**。

---

## 0 · 三条路，先选一条

| 路径 | 用什么 | 适合 | 风险 |
|---|---|---|---|
| **A · 网页界面**（主推） | `streamlit run` | 老师站在旁边看，你自己点 | 浏览器弹窗、端口占用 |
| **B · 命令行**（备用） | `python3 -m tga.cli` | 网页打不开时立刻切 | 几乎没有 |
| **C · 纯离线兜底** | 打开 `demo_kit/*/expected.md` | 电脑挂了 / 装不上环境 | 只能讲，不能跑 |

启动时间：网页 ≈8 秒，命令行 ≈2 秒，离线 0 秒。
**现场策略：A 主用，B 提前开一个终端窗口待命，C 永远在文件夹里躺着。**
三条路输出的是同一套数字，所以中途切换不会打脸。

---

## 1 · 先确认这台 Mac 能不能跑（30 秒）

打开「终端」（`⌘ + 空格` → 输入 `Terminal`），粘贴：

```bash
sw_vers -productVersion && uname -m && python3 --version
```

对照下表：

| 输出 | 含义 | 要做的事 |
|---|---|---|
| `14.x` / `15.x` | macOS 版本，都行 | — |
| `arm64` | Apple Silicon（M1–M4） | 正常，下面按 arm64 装 |
| `x86_64` | Intel Mac | 正常，速度约慢 2 倍，仍够用 |
| `Python 3.9.x` | **这是 macOS 自带的，不能用** | 必须先装 3.11，见 §2.1 |
| `Python 3.10`–`3.12` | 可以直接用 | 跳到 §2.2 |

> **为什么不能用 3.9**：numpy 2.x / scipy 新版已不再提供 3.9 的预编译包，pip 会退回去**从源码编译**，在 Mac 上要跑十几分钟还可能失败。这是最常见的翻车点。

---

## 2 · 一次性安装（5–10 分钟，只做一次）

### 2.1 装 Python 3.11

**有 Homebrew**（终端输入 `brew --version` 有输出就是有）：

```bash
brew install python@3.11
```

**没有 Homebrew**：去 [python.org/downloads](https://www.python.org/downloads/) 下 3.11 的 macOS 安装包，双击装完即可。装完终端里用 `python3.11` 调用。

验证：

```bash
python3.11 --version     # 应输出 Python 3.11.x
```

### 2.2 把项目放到本地并建虚拟环境

把 `TalentGuard_code.zip` 解压到**用户目录**（不要放 iCloud 同步目录、不要放只读位置）：

```bash
cd ~/Downloads
unzip TalentGuard_code.zip -d ~/
cd ~/talent-guard
python3.11 -m venv .venv
source .venv/bin/activate
```

激活成功的标志：命令行提示符前面出现 `(.venv)`。

> 之后**每次**新开终端窗口，都要先 `cd ~/talent-guard && source .venv/bin/activate`，否则会用到系统 Python 而报「找不到模块」。

### 2.3 装依赖

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

约 1–3 分钟。**Apple Silicon 若在 opencv 上卡住或报错**，改用：

```bash
pip install --only-binary :all: -r requirements.txt
```

> `--only-binary :all:` 的意思是「只装预编译包，不许现场编译」。在 Mac 上这条能挡掉 90% 的安装失败。
>
> 不用手动锁版本：opencv 4.8 与 5.x 都验证过，numpy 2.x、pypdf 7.x、langgraph 1.x 也都能跑，代码里已经做了兼容处理。

### 2.4 自检（必做，别跳过）

```bash
make test          # 期望：11 passed
./demo_kit/run_all.sh
```

`make test` 报 `command not found: make` 说明没装 Xcode 命令行工具，用等价命令代替：

```bash
python -m pytest -q tests/
```

`run_all.sh` 期望看到四个结论（数字必须一致，不一致说明环境有问题，先别上台）：

| 案例 | 决策 | 风险 |
|---|---|---|
| `1_clear` | **CLEAR** | 0.14 |
| `2_video_only` | **BLOCK** | 0.74 |
| `3_review_reflect` | **REVIEW** | 0.55 |
| `4_full_attack` | **BLOCK** | 1.00 |

若 `run_all.sh` 报 `Permission denied`：

```bash
chmod +x demo_kit/run_all.sh
```

---

## 3 · 演示素材：四个已经调好的案例

`demo_kit/` 里每个文件夹都是**一个完整申请**（CV + 视频 + 音频），结论是我们提前跑定并核过的，现场不要临时换文件。

| 文件夹 | 里面是什么 | 结果 | 你要讲的一句话 |
|---|---|---|---|
| `1_clear` | 三份都是干净文件 | **CLEAR 0.14** | 「先看正常的一份，它不该报警。」 |
| `2_video_only` | 只把视频换成换脸，CV 和音频**不变** | **BLOCK 0.74** | 「只换一个文件，结论就翻了——因为视频专家给出了 0.88。」 |
| `3_review_reflect` | 只把音频换成拼接 | **REVIEW 0.55** | 「落在不确定区间，系统自己重检了一次，然后交给人。」 |
| `4_full_attack` | 三份全中（白字注入 + 换脸 + 语音合成） | **BLOCK 1.00** | 「三个专家都说话了，风险 1.00。」 |

每个文件夹里还有 `expected.md` 和 `expected.json` —— 这是**兜底证据**：如果现场跑不起来，直接打开 `expected.md` 讲，内容一模一样。

> `2_video_only` 和 `1_clear` 用的是**同一份 CV、同一段音频**。这是故意的：只有一个变量，老师一眼就能看出「结论是被视频专家改写的」，而不是「换了个候选人所以变了」。

---

## 4 · 路径 A：网页界面（主推）

### 4.1 启动

```bash
cd ~/talent-guard
source .venv/bin/activate
streamlit run app/streamlit_app.py
```

约 5–8 秒后浏览器自动打开 `http://localhost:8501`。若没自动开，手动访问该地址。

**端口被占用**（提示 `Port 8501 is already in use`）：

```bash
streamlit run app/streamlit_app.py --server.port 8502
```

**只想在本机看、不想让 macOS 弹「是否允许接受传入网络连接」**：

```bash
streamlit run app/streamlit_app.py --server.address 127.0.0.1
```

### 4.2 现场操作流程（3 分钟，含台词）

> 全部操作在**左侧边栏**：三个上传框 + 一个蓝色按钮 `Run forensic review`。
> 换案例时，先把三个上传框的 `×` 都点掉再上传新文件，避免复用上一轮的文件。

#### 第一步 · 案例 1，先建立「它会说 CLEAR」（约 40 秒）


**①** 上传 `demo_kit/1_clear/` 里的 `cv.pdf`、`video.mp4`、`audio.wav`

**②** 点 `Run forensic review`

**③** 屏幕上出现 `🟢 CLEAR`、`Risk score 0.14`、`Latency ≈ 300 ms`

> 「三份干净文件，风险 0.14。注意这不是『没查』——是查了 24 项测量，全部落在正常范围，所以它敢说 CLEAR。」


**④** 点开 `resume` 那个折叠框，指一下 `all measurements inside the authentic range`

#### 第二步 · 案例 2，只换一个文件（约 60 秒，全场重点）


**①** 清空三个上传框，上传 `demo_kit/2_video_only/` 的三个文件

**②** 点运行 → `🔴 BLOCK`、`Risk score 0.74`

**③** 指专家结论那一行：`video: p = 0.88`，而 `resume` 是 0.03、`audio` 是 0.14

> 「同一份简历，同一段音频，只换了视频。风险从 0.14 变成 0.74。这个 BLOCK 不是三个专家投票投出来的，是视频专家一个人扛起来的——这就是为什么每个专家要保留独立结论，而不是只报一个总分。」


**④** 点开 `video` 折叠框，念出第一条证据（rPPG 缺失或高频占比异常）

#### 第三步 · 案例 4，三份全中（约 60 秒，收尾）


**①** 清空，上传 `demo_kit/4_full_attack/`

**②** 运行 → `🔴 BLOCK`、`Risk 1.00`

**③** 往下滚到 **Evidence chain** 表格

> 「三份全中。这张表就是 recruiter 实际看到的东西：第 4 行，第 1 页第 945 个字符处有 69 个白色字形，贡献 0.90；第 5 行，语义判官发现两句话是在对读者说话，不是在描述候选人。每一条都能点回原文位置——所以人可以复核，而不是相信一个数字。」


**④** 指一下底部的 `HITL_REQUIRED` 与 `PDPO_REDACTION`

> 「最后一行是硬约束：系统只能『暂缓』，不能『拒绝』。这个决定必须有人签字。」

#### 可选 · 案例 3，被追问「不确定的时候怎么办」时用

上传 `demo_kit/3_review_reflect/` → `🟠 REVIEW 0.55`，右上角 `Reflection passes: 1`。

> 「落在 0.35–0.65 之间，它自己重检了一次，重检完还是不确定，就交给人。我们不假装知道。」

## 5 · 路径 B：命令行（网页打不开时，10 秒切过去）

在**已经激活虚拟环境**的终端里：

```bash
cd ~/talent-guard

python -m tga.cli \
  --resume demo_kit/4_full_attack/cv.pdf \
  --video  demo_kit/4_full_attack/video.mp4 \
  --audio  demo_kit/4_full_attack/audio.wav \
  --case-id demo --md out/demo.md
```

屏幕直接打印决策 + 专家结论 + 证据链表格。**效果比网页更适合投影**（纯文字、字大、对比度高）。

想存成文件给老师：

```bash
--json out/demo.json --md out/demo.md
```

一条命令跑完四个案例：

```bash
./demo_kit/run_all.sh
```

---

## 6 · 上台前检查清单

### 提前一天

- [ ] 在**要带去现场的那台 Mac 上**完整走一遍 §2.4 自检（不要只在别的机器上验过）
- [ ] `./demo_kit/run_all.sh` 四个数字全对
- [ ] 断网跑一遍：`sudo ifconfig en0 down` 之后仍能跑（本项目**不需要联网**），再 `sudo ifconfig en0 up` 恢复
- [ ] 把 `~/talent-guard` 整个文件夹复制一份到桌面，命名 `TalentGuard_BACKUP`（U 盘再存一份）
- [ ] `demo_kit/` 四个 `expected.md` 打印或存到手机里

### 提前 30 分钟

- [ ] 插上电源（电池模式下 macOS 会降频，界面会变卡）
- [ ] 开启「勿扰模式」：右上角控制中心 → 专注 → 勿扰（挡掉微信、邮件、系统更新弹窗）
- [ ] 关掉自动更新：系统设置 → 通用 → 软件更新 → 自动更新全关
- [ ] 浏览器只留一个标签页；关掉所有会弹通知的网页
- [ ] 先跑一次 `streamlit run`，让依赖全部加载进缓存（第一次启动慢，第二次快）
- [ ] 把终端字号调大：`⌘ +`，让旁边的人也能看清
- [ ] 屏幕亮度调到 80% 以上（会场灯光通常很亮）

### 上台前 1 分钟

- [ ] 终端窗口 1：Streamlit 已启动，浏览器停在 `localhost:8501`
- [ ] 终端窗口 2：`cd ~/talent-guard && source .venv/bin/activate` 已就位（备用命令行）
- [ ] `demo_kit` 文件夹已在 Finder 里打开，四个子文件夹可见
- [ ] poster 上 §4 证据链、§11 消融、§12 局限三处，手指能立刻指到

---

## 7 · 故障排查

| 现象 | 原因 | 解决 |
|---|---|---|
| `zsh: command not found: python3.11` | 没装或没进 PATH | `brew install python@3.11`，或直接用 python.org 安装包 |
| `ModuleNotFoundError: No module named 'tga'` | 没激活虚拟环境 / 不在项目根目录 | `cd ~/talent-guard && source .venv/bin/activate` |
| `ModuleNotFoundError: No module named 'cv2'` | 依赖没装完 | `pip install opencv-python` |
| `module 'cv2' has no attribute 'CascadeClassifier'` | 旧版代码 + opencv 5 | 本项目已兼容；若仍报错说明用的不是这份代码 |
| `Port 8501 is already in use` | 上次没关干净 | `--server.port 8502`，或 `pkill -f streamlit` |
| 浏览器打开是空白 / 一直转圈 | Streamlit 还在启动 | 等 10 秒刷新；终端里出现 `You can now view your Streamlit app` 才算就绪 |
| 上传视频后报 `no frames decoded` | 视频是 HEVC/H.265 或 `.mov` | **只用 demo_kit 里的 mp4**；自己转码用 `ffmpeg -i in.mov -c:v libx264 out.mp4` |
| 上传后没反应 | 三个框都空 / 没点按钮 | 至少上传一个文件，再点 `Run forensic review` |
| 结果和说明书数字不一样 | 换了文件，或模型文件缺失 | 只用 `demo_kit` 里的文件；`results/models/` 两个 json 必须在 |
| `make: command not found` | 没装 Xcode 命令行工具 | 用 `python -m pytest -q tests/` 代替 |
| `Permission denied: ./demo_kit/run_all.sh` | 解压丢了执行权限 | `chmod +x demo_kit/run_all.sh` |
| 界面很卡、每步都等 | 电池模式降频 / 后台在跑 Spotlight 索引 | 插电；`mdutil -a -i off` 临时关索引 |
| 中文文件名上传后报错 | 路径编码问题 | 重命名成英文再上传 |

---

## 8 · 五件不要在现场做的事

1. **不要跑 `make data`。** 会重新生成 200 个文件，约 90 秒，而且屏幕上一片滚动日志，观感极差。数据已经在了。
2. **不要跑 `make bench`。** 25 秒的重计算，还会覆盖 `results/`，中途被打断可能留下半套结果。
3. **不要现场装包。** 一旦 `pip install` 开始跑，你就失去了对时间的控制。
4. **不要用自己临时找的文件演示。** 换脸视频如果不是 mp4/H.264，OpenCV 直接读不出帧，屏幕上会是一行红字。
5. **不要承诺「它能抓所有深伪」。** 讲稿第 12 节已经写好了实话：留一族泛化只有 4/9。老师问起来，答「这是分诊工具，不是判决器」，比硬撑安全得多。

---

## 9 · 命令速查

```bash
# 每次开始
cd ~/talent-guard && source .venv/bin/activate

# 网页演示
streamlit run app/streamlit_app.py
streamlit run app/streamlit_app.py --server.port 8502          # 端口占用时

# 命令行演示（单案例）
python -m tga.cli --resume demo_kit/4_full_attack/cv.pdf \
                  --video  demo_kit/4_full_attack/video.mp4 \
                  --audio  demo_kit/4_full_attack/audio.wav \
                  --case-id demo --md out/demo.md

# 四个案例连跑
./demo_kit/run_all.sh

# 自检
python -m pytest -q tests/

# 彻底重来（会删掉生成的数据，需重新 make data）
make clean
```

---

## 10 · 目录里什么是必须的

```
talent-guard/
├── tga/                  ← 核心代码，必须
├── app/streamlit_app.py  ← 网页入口，必须
├── demo_kit/             ← 四个演示案例 + 兜底输出，必须
│   ├── 1_clear/          cv.pdf  video.mp4  audio.wav  expected.md  expected.json
│   ├── 2_video_only/
│   ├── 3_review_reflect/
│   ├── 4_full_attack/
│   └── run_all.sh
├── results/models/       ← 两个已训练模型，必须（缺了视频/音频会退化成启发式）
├── results/figures/      ← poster 用图，演示不需要
├── bench/data/           ← 完整基准（200 个文件），演示不需要，可删
└── poster/ docs/         ← poster 与讲稿源文件
```

**打包带走的最小集**：`tga/` + `app/` + `demo_kit/` + `results/models/` + `requirements.txt`，约 3 MB。

---

## 附：老师可能要求「你自己跑一遍」时

他指哪一块，你就跑哪一块，别跑全套：

| 他说 | 你做 | 耗时 |
|---|---|---|
| 「现场跑一个」 | `run_all.sh` 里的任意一个案例 | 3 秒 |
| 「换一个文件试试」 | 只换视频，其余不变（案例 1 → 案例 2 的做法） | 5 秒 |
| 「指标怎么来的」 | 打开 `results/metrics.json`，或指 poster §10 | 0 秒 |
| 「能复现吗」 | `python -m pytest -q tests/` | 2 秒 |
| 「没有 key 也能跑？」 | 指右上角 `judge=rule`，说明离线规则判官 | 0 秒 |

---

## 附 2 · 一页速记卡

> 打印出来夹在 poster 后面。台上只记这三块，其余都可以现查。

**① 四个案例的结论**（数字说错一定会被追问）

| 文件夹 | 决策 | 风险 | 谁在说话 |
|---|---|---|---|
| `1_clear` | CLEAR | 0.14 | 三个专家都沉默 |
| `2_video_only` | BLOCK | 0.74 | 只有视频专家（0.88） |
| `3_review_reflect` | REVIEW | 0.55 | 音频 0.81，落进不确定区间 |
| `4_full_attack` | BLOCK | 1.00 | 三个都说话 |

**② 三条命令**

```bash
cd ~/talent-guard && source .venv/bin/activate     # 每次开始
streamlit run app/streamlit_app.py                  # 网页演示
./demo_kit/run_all.sh                               # 命令行跑四个案例
```

**③ 必须脱口而出的三个数字**

- **92% / 84% / 0** —— GUARD 的准确率、召回、假阳率（对照关键词基线的 53% / 20% / 58%）
- **0.97** —— 三模态融合的 AUC；单模态只有 0.63–0.67
- **4 / 9** —— 留一族泛化，只有 4 个攻击族能迁移。这是我们的诚实边界，被问到就主动说

**被问住时的万能接法**：先给数字，再给限定条件，最后给下一步。例如——
「融合 AUC 0.97，但那是在我们自己生成的合成媒体上；换成 FaceForensics 的真实深伪，我们预期会掉，这也是下一步要做的。」
