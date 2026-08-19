# wechat-image-post

一个可直接安装给 Claude / 任意 Agent 使用的 **Skill**：帮自媒体创作者快速做出微信公众号贴图——封面图、金句卡/语录图、教程卡、清单卡、系列套图，覆盖 25 个内置内容类目、24 种美术风格，并支持完全自定义风格。图片生成走你自己的 QianFlow（`img.bestsvps.com`）API 中转，最终的中文标题/正文一律用确定性排版渲染，不会出现 AI 画错字。

## 这是什么

这不是一个"画一张图"的玩具脚本，而是一整套可复用的工作流 + 工具箱：

- **风格库**：`assets/visual-library.json` —— 10 个目标 × 24 个美术风格 × 25 个内容类目 × 30 个场景，全部机器可读、互相校验。用 `scripts/style_router.py` 查询、打分推荐、组合出无字 prompt。
- **自定义风格**：不改内置库文件，用 `assets/custom-style.template.json` 定义自己的风格，`--extra-library` 一个参数合并进来，照样跑同一套校验。
- **QianFlow 客户端**：`scripts/qianflow_image.py`，安全地对接 OpenAI 兼容图片接口——模型发现、异步任务提交/轮询、SSRF 防护的下载校验、可恢复的任务状态、离线 fixture 测试。
- **确定性中文排版**：`scripts/render_cards.py`（Pillow），把生成的背景/插画当"图层"，标题、正文、金句、序号、脚注全部本地渲染，字体大小自适应换行。
- **一整套项目工作流**：`scaffold_project.py` → 写 `_work/content-spec.json` → `generate_tile.py` 生图 → `render_cards.py` 合成 → `make_contact_sheet.py` / `build_preview.py` 预览 → `validate_package.py` 校验 → `package_project.py` 打包交付。

详细使用方式见 [`SKILL.md`](SKILL.md)——这是给 Agent 读的操作手册；下面这份 README 是给人看的项目说明。

## 环境要求

- Python 3.10+
- [Pillow](https://pypi.org/project/Pillow/)（唯一的第三方依赖，其余全部标准库）
- 你自己的 QianFlow API Key（`QIANFLOW_API_KEY`），见下方《千流 API 中转平台》

```bash
pip install Pillow
```

## 快速开始

### 装成 Skill 给 Agent 用

把整个 `wechat-image-post/` 目录复制到你的 Agent 支持的 Skill 目录下即可被自动发现，例如：

```bash
# Claude Code：项目级
cp -r wechat-image-post <你的项目>/.claude/skills/

# Claude Code：用户级（所有项目可用）
cp -r wechat-image-post ~/.claude/skills/
```

之后直接跟 Agent 说"帮我做一张职场类的公众号封面图"之类的请求，Agent 会按 `SKILL.md` 里的流程自己调用这里的脚本。

### 直接当命令行工具用

```bash
cd wechat-image-post/scripts

# 看看有哪些内容类目
python style_router.py list domains --pretty

# 针对一个类目 + 目标，推荐风格和场景组合
python style_router.py recommend --domain dm-career-work --goal g-click --category cover --limit 5

# 组合出一条无字 prompt
python style_router.py compose \
  --domain dm-career-work --style vs-swiss-geometry --scene sc-cover-conflict \
  --subject "a single overflowing inbox next to one calm empty desk" \
  --aspect-ratio 21:9 --output prompt.txt

# 查看当前 Key 能用的模型
python generate_tile.py models

# 先离线看请求长什么样，不花钱、不联网
python generate_tile.py submit --prompt-file prompt.txt --model <模型ID> \
  --size 1536x640 --output-dir out --name cover --dry-run

# 确认要花钱之后再真正提交
python generate_tile.py submit --prompt-file prompt.txt --model <模型ID> \
  --size 1536x640 --output-dir out --name cover --confirm-spend
```

完整的"一整套贴图"项目工作流（含中文文字合成、预览、打包）见 [`SKILL.md`](SKILL.md) 的 Path B。

## 千流（QianFlow）API 中转平台

图片生成走 `https://img.bestsvps.com/v1`，OpenAI 兼容的 `/v1/images/generations/async`、`/v1/images/edits/async`、`/v1/images/tasks/:task_id`。`references/qianflow-api-contract.md` 是从平台接口文档整理出的机器契约；`references/qianflow-safety.md` 是凭证管理、幂等、失败处理的完整规则。API Key 只从环境变量 `QIANFLOW_API_KEY` 读取，绝不写进命令行参数、prompt 文件或产物包。

## 内置内容类目（25 个）

AI 与软件教程 · 自媒体与内容运营 · 职场与效率 · 商业与创业 · 财经与商业分析 · 科普与科学 · 健康与生活方式 · 教育与学习方法 · 亲子与家庭 · 心理与情绪 · 读书与文化 · 历史与人文 · 旅行与地理 · 美食与烹饪 · 家居与生活美学 · 时尚与美妆 · 设计与摄影 · 数码与产品评测 · 人物与个人成长 · 环保与自然 · 宠物萌宠 · 汽车 · 游戏电竞 · 运动健身 · 影视娱乐

每个类目都预先绑定了适配的美术风格、推荐场景、以及该类目专属的生成禁忌（比如宠物类目禁止冒充用户真实宠物、影视类目禁止生成真实公众人物肖像）。不够用就按 [`assets/custom-style.template.json`](assets/custom-style.template.json) 加自己的风格。

## 安全设计

- 生图 prompt 一律无字，最终中文由本地渲染器排版，避免 AI 生成的中文出现错字/乱码。
- 没有 `--confirm-spend` 就绝不真正调用付费接口；`--dry-run` 可以离线看到完整请求。
- 下载图片只信任显式批准的 HTTPS 域名，做了 DNS 解析校验、私网地址拦截、体积/像素/格式上限，防止 SSRF 和解压炸弹。
- 每一次真实提交都会追加记录到项目内的 `_work/spend-log.json`，方便自查花了多少任务。
- 打包脚本会把 `_work/`（prompt、任务状态、花费日志、凭证）排除在最终交付物之外。

## 目录结构

```text
wechat-image-post/
├─ SKILL.md                          # Agent 操作手册（先读这个）
├─ references/                       # 各主题的规则细节
├─ assets/                           # 风格库、自定义风格模板、项目文件模板
└─ scripts/                          # 全部可执行工具，纯 stdlib + Pillow
```

## License

MIT，见 [LICENSE](LICENSE)。使用本 Skill 生成的图片内容、以及是否符合微信公众号平台规则，由使用者自行负责。
