# 内部设计生成能力（kimi-design 复刻版）设计开发文档

> 版本：v1.0 · 2026-12-04
> 读者：内部 agent 产品组、平台工程组
> 前置文档：《pptd → PPTX 自研渲染器技术评估》（pptd-renderer-tech-assessment.md）
> 本文定位：从头实现一套「模型生成设计图纸 → 校验 → 渲染出图」的完整能力；CLI 工具链全部用 Python 实现

---

## 1. 目标与范围

### 1.1 目标

在内部桌面 agent 产品上复刻 kimi-design 的端到端能力：用户用自然语言提出设计需求（海报 / 信息图 / 社交媒体图 / 幻灯片），agent 生成结构化设计图纸（pptd），Python 工具链完成校验与渲染，产物以 PNG（必选）和 PPTX（后置）交付。

### 1.2 范围划分

| 范围内（本文档） | 范围外（已有文档或后续立项） |
|---|---|
| pptd 解析与 schema 校验（check） | pptd → PPTX 导出器（见前置评估，P0 4–6 人周，二期立项） |
| pptd → PNG 渲染（shot） | 可视化编辑器（明确不做，用对话迭代替代） |
| PPTX → pptd 反向转换（convert，可选） | 生图 / 搜图素材管线（复用内部现有能力） |
| 技能包（prompt 资产）改造 | 模型选型与训练 |

### 1.3 成功标准

- 三份已有样稿（路线一 deck、路线三 deck、预告海报）通过自研 check 零误报、自研渲染与官方渲染视觉 diff（SSIM）达标
- 端到端闭环：自然语言需求 → 首版产物 ≤ 3 轮校验修复 → PNG 交付
- 新增设计需求回归集 check 零告警率 ≥ 95%

---

## 2. 总体架构

```
┌─────────────────────────────────────────────────────────┐
│ 编排层（agent 运行时，已有）                                │
│   生成 → check → 回喂修复 → shot → 模型目检 → 交付          │
├─────────────────────────────────────────────────────────┤
│ 知识层（技能包，Markdown 资产）                              │
│   SKILL.md / pptd.md / design.md / profiles×12 / fonts.md │
├─────────────────────────────────────────────────────────┤
│ 工具层（本文档新建：Python 包 pptd-tools）                    │
│   check（校验）  shot（渲染 PNG）  convert（PPTX→pptd，可选） │
├─────────────────────────────────────────────────────────┤
│ 资产层                                                    │
│   字体注册表（内网 TTF）  FontAwesome SVG  ECharts（前端资源） │
└─────────────────────────────────────────────────────────┘
```

关键事实：三层之间只有**文件契约**（pptd 目录结构），没有进程耦合。工具层可独立测试、独立演进。

---

## 3. 核心设计决策（ADR）

### ADR-1：完整沿用 pptd v2 作为中间语言，不自造 DSL

理由：
- pptd.md 是现成的、低熵的完整规范（7 种元素、3 级主题系统、明确的默认值链），模型犯错空间小，校验器能兜底
- 与 Kimi 生态已产出的资产（已有 deck、海报）互通，回归测试语料现成
- 自造 DSL 等于同时发明格式 + 写规范 + 调教模型，工作量翻三倍且质量不可控

代价与对策：规范版权属 Moonshot，内部参照实现需法务确认（风险表 R-6）。

### ADR-2：PNG 渲染走「HTML/SVG + 无头 Chromium」捷径，不造排版引擎

- text → 绝对定位 div；shape → SVG path；image → img；table → HTML table；icon → 内联 SVG
- **chart → ECharts**：pptd 图表系统明确遵循 ECharts 哲学（series/encode/dataLabels 概念一一对应），映射层很薄
- 截图 → Playwright 驱动 Chromium，`document.fonts.ready` + ECharts 渲染完成信号后整页截图
- 浏览器的文字排版引擎替我们消灭了渲染器开发中最难的部分

备选及否决理由：Skia/Cairo 自绘（排版引擎工作量失控）；python-pptx 出 PPTX 再 LibreOffice 转图（链路长、样式损耗大，但保留为 PPTX 导出期的回归对照，见前置评估 §5）。

### ADR-3：check 必须纯 Python、毫秒级，不启动浏览器

check 在编排闭环中被反复调用（每轮修复一次），启动 Chromium（秒级）不可接受。
文字溢出检测改用 **fontTools 字体度量**：按富文本解析出每个 run 的字体/字号，查 hmtx 表算前进宽度，自实现断行算法（CJK 任意断、拉丁按词断、标点悬挂规则简化），与 Chromium 实测结果校准容差。
check 的告警阈值参数（宽/高容差比、最小溢出像素）与官方 CLI 同名同义，便于对齐。

### ADR-4：CLI 命令与参数兼容官方 kimi-slides

命令名、子命令、参数（`-p` 页码、`-s` 严重级、`--level`、溢出容差三参数、`--scale`、`--fontDir`、`--format`）全部对齐。好处：技能包文档中的 CLI 用法段落几乎不用改；过渡期内自研 CLI 与官方二进制可互换，互为回归基准。

### ADR-5：样式解析器（resolver）是第一个要写的模块

pptd 的文本 5 级继承链、表格 8 级链、图表 3 级链共用同一套合并语义（就近覆盖、数组整体替换、$token 解析期展开）。resolver 做对了，check 和 render 两个方向全部受益；做错了每个元素都会出样式 bug。任何元素实现之前先完成 resolver 及其单测。

---

## 4. Python 包详细设计

### 4.1 模块树

```
pptd_tools/
├── __init__.py
├── cli.py                 # typer 入口：check / shot / convert
├── model.py               # pydantic v2 模型：Presentation / Page / 7 种元素 / Theme
├── loader.py              # 多文件工程加载、pages 引用解析、YAML 1.2 读取
├── resolve.py             # ★ 样式继承解析器（ADR-5）
├── fonts.py               # 字体注册表、fallback 映射、fontTools 度量缓存
├── measure.py             # 文字测量：富文本→run 序列→断行→宽高估算
├── check/
│   ├── framework.py       # 规则注册表、严重级（Error/Warning）、输出格式
│   ├── rules_schema.py    # pydantic 校验失败 → 结构化 issue
│   ├── rules_bounds.py    # 元素越界 / 负尺寸 / 页面引用缺失
│   ├── rules_text.py      # 文字宽/高溢出（容差参数化）
│   ├── rules_refs.py      # $token 未定义、字体未声明、媒体文件缺失
│   ├── rules_table.py     # columnWidths/rowHeights 归一、合并区跳格
│   └── rules_chart.py     # 13 种图表系列约束、混排兼容、encode 列校验
├── render/
│   ├── html/
│   │   ├── builder.py     # Page → HTML 文档（jinja2）
│   │   ├── richtext.py    # 富文本标签 → HTML span/p（白名单解析）
│   │   ├── shapes.py      # 177 种预设形状 → SVG path（参数化 adjustments）
│   │   ├── tables.py      # 表格 + BorderSpec 四边独立 + 合并区
│   │   ├── charts.py      # pptd series/encode → ECharts option JSON
│   │   └── assets/        # echarts.min.js、页面模板、base.css
│   └── driver.py          # Playwright 截图驱动（常驻 browser 实例复用）
├── convert/
│   └── pptx_reader.py     # python-pptx + lxml：PPTX → pptd 目录
└── evals/
    ├── corpus/            # 回归语料：三份样稿 + 新增需求集
    ├── align_check.py     # 与官方 CLI 输出对齐率
    └── diff_render.py     # 与官方 screenshot 的 SSIM 视觉回归
```

### 4.2 关键算法与实现要点

**resolver（resolve.py）**
```
resolve_style(element) = merge(
    主题 textStyle 引用 → content 内联字段 → <p> 段落样式 → <span> 内联样式 → 富文本语义标签
)   # 文本链，5 级，就近覆盖
merge 规则：标量就近覆盖；对象一层浅合并；数组整体替换；$token 在进入 merge 前全部展开
```
表格链 8 级按 cell → textStyle → firstRow/lastRow → firstColumn/lastColumn → bodyStyles 循环 → cellStyle → 默认值，rowOverColumn 仲裁单独实现并重点单测。

**文字测量（measure.py）**
- 输入：bounds、resolve 后的 run 序列（text / fontFamily / fontSize / bold / letterSpacing / lineHeight|lineHeightPx）
- fontTools 加载 TTF 取 `hmtx` 前进宽 + `OS/2` 行高；字族→文件由 fonts.py 注册表解析（含 fallback）
- 断行：max-width 贪心装箱；CJK/全角标点可在任意字符间断；拉丁按空格/连字符断；`wrap: false` 直接测单行总宽
- 输出：估算宽/高 → 与 bounds 比较，超出 `1 + ratio` 且超过 min-px 才报（容差参数与官方 CLI 对齐）
- 校准：evals 中跑一批已知溢出/不溢出样本，对照 Chromium `getBoundingClientRect` 实测值调容差默认值

**形状几何（shapes.py）**
- 177 种 prstGeom 的几何定义来自 ECMA-376（OOXML 公开规范），逐个实现为「adjustments → SVG path」的参数化函数
- 分期：M2 先实现样稿实际用到的 + 常用 30 种（rect/roundRect/ellipse/triangle/arrow 系/callout 系/star 系/donut/chevron 等），M3 后补齐
- custom 形状：SVG path 直接透传（M/L/H/V/C/S/Q/A/Z 子集），内外轮廓 sweep 规则照规范实现

**图表映射（charts.py）**
- pptd series → ECharts series 基本直译；encode {x,y} → dataset.encode；dataLabels/legend/axis 配置逐项映射
- seriesDefaults 一层浅合并、stack 分组、配色循环（内置 10 色板）按规范实现
- treemap/sunburst/sankey/heatmap/waterfall 五种在 ECharts 均有对应物，概念映射即可
- 页面模板内联 echarts.min.js（内网化，无 CDN 依赖）

**截图驱动（driver.py）**
- 常驻一个 Chromium 实例（Playwright `launch_persistent_context`），每次渲染新开 page，避免每次冷启动
- viewport = 页面 size × scale（默认 2，与官方一致）；`document.fonts.ready` + 自定义 `window.__chartsDone` 信号双等待
- 输出 `page-<N>.png`，目录约定 `<inputDir>_screenshot`，与官方 CLI 一致

**YAML 读取（loader.py）**
- 使用 ruamel.yaml（YAML 1.2），规避 PyYAML 的 1.1 布尔值坑（`yes/no/on/off`）
- 主入口 → pages 相对路径解析，全部限制在工程目录内（安全约束：拒绝目录外引用）

### 4.3 CLI 接口规格

```
pptd check <dirPath> [-p 页码] [-s 严重级] [--level keep|auto]
           [--text-overflow-width-ratio n] [--text-overflow-height-ratio n]
           [--text-overflow-min-overflow-px n]
pptd shot  <input> [-o 输出目录] [-p 页码] [--scale n] [--fontDir dir] [--format png|jpg]
pptd convert <pptx路径> [-o 输出目录]        # 可选，三期
```

- check 输出格式逐行对齐官方：`[fixed: bool][Severity:Type] 文件 id="..." 描述`，方便编排层复用同一套解析正则
- 退出码：0 = 无 Error；1 = 有 Error 或输入非法

---

## 5. 技能包改造清单

从 kimi-design 技能包派生，改动点：

| 文件 | 处理 |
|---|---|
| SKILL.md | **改写交付段落**：kimi_ref/编辑器交付 → 内部产物卡 API；CLI 名 kimi-slides → pptd；其余流程（读参考→定 genre→设计→check→截图目检）原样保留 |
| reference/pptd.md | 原样采用（内部规范文档，标注来源） |
| reference/design.md + profiles×12 | 原样采用；逐步补充内部品类（如「内部汇报」「BI 截图美化」） |
| reference/fonts.md | 改写为内网字体注册表说明 + fallback 映射表 |
| reference/shapes.md | 原样采用，作为 shapes.py 的实现对照表 |

---

## 6. 编排闭环（agent 侧约定）

```
draft  = model.generate(系统提示 + pptd.md + 命中的 profile, 用户需求)
for round in 1..3:
    issues = pptd check(draft)
    if issues 无 Error: break
    draft  = model.repair(draft, issues)      # issues 原文回喂
pngs   = pptd shot(draft)
review = model.visual_inspect(pngs)           # 模型目检截图，提出美学修复
if review 有修改: 改 pptd → 再 check → 再 shot（最多 2 轮）
deliver(pngs + pptd 源文件)
```

工具层对此的唯一契约：check 输出机器可解析、shot 输出路径稳定。

---

## 7. 里程碑与工作量

以 1 名熟悉 Python + 前端的工程师估算（含单测，不含联调 buffer）：

| 里程碑 | 内容 | 工作量 | 出口标准 |
|---|---|---|---|
| M0 技术验证 | Playwright 渲染最小 pptd 出图；fontTools 测字与 Chromium 实测偏差报告 | 0.5 周 | 两条技术路线各跑通 hello-world |
| M1 check MVP | model/loader/resolver + schema/bounds/refs/text 规则 | 1.5 周 | 三份样稿零误报；构造的 20 个坏例全检出 |
| M2 render MVP | richtext/shapes(30 种)/image/fonts + driver | 2 周 | 海报样稿视觉 diff 达标 |
| M3 表格与图表 | tables/charts/line/icon + shapes 补全 | 2 周 | 两份 deck 样稿视觉 diff 达标 |
| M4 质量加固 | evals 回归管线、容差校准、badcase 修复 | 1 周 | 语料全绿，对齐率报告 |
| M5 convert（可选） | PPTX → pptd | 2 周 | 覆盖「改旧 PPT」场景 |
| M6 PPTX 导出（二期） | 见前置评估 P0 | 4–6 周 | 可编辑 PPTX 交付 |

**M1–M4 合计约 7 人周**，跑通「海报 + 幻灯片 → PNG」完整链路；M6 另立项。

## 8. 测试与质量保障

- **金标准语料**：三份已有样稿 + 每期新增真实需求入库
- **check 对齐**：同一批文件，自研与官方 CLI 输出比对，对齐率纳入 CI 看板
- **渲染回归**：以官方 screenshot 为 ground truth，SSIM diff 阈值告警（参考官方 --compare 的 0.02 像素比阈值）
- **容差校准**：measure.py 的溢出判断与 Chromium 实测值做持续偏差监控
- **模糊测试**：随机破坏合法 pptd（越界/缺引用/错误类型），check 必须全部检出

## 9. 风险登记册

| # | 风险 | 等级 | 缓解 |
|---|---|---|---|
| R-1 | fontTools 测字与浏览器排版存在系统性偏差，溢出误报/漏报 | 中 | ADR-3 校准机制 + 容差参数开放给编排层 |
| R-2 | 177 种形状几何参数逐个核对易错 | 中 | 分期覆盖；每种形状渲染后与官方截图逐一 diff |
| R-3 | ECharts 渲染风格与官方存在细节差异（刻度、留白） | 低 | 目标定「语义无损」非像素一致；diff 阈值兜底 |
| R-4 | 表格 8 级样式链实现出错 | 中 | 单测全覆盖 + 真实 deck 语料（前置评估 §6 同判） |
| R-5 | 字体授权 | 低 | 思源系 OFL、MiSans 免费商用；其余逐个过法务；fallback 映射表兜底缺失字体 |
| R-6 | pptd 规范及技能文档的版权归属 Moonshot | 中 | 参照实现前法务确认；profiles 文案长期可逐步改写为内部原创 |
| R-7 | 模型生成质量波动 | 低 | check 硬门 + 修复轮次上限 + 回归集监控 |

## 10. 依赖清单

- Python ≥ 3.11；pydantic v2、ruamel.yaml、fontTools、jinja2、playwright（+ Chromium）、typer
- 二期：python-pptx、lxml
- 资产：内网字体库（TTF + manifest.json）、FontAwesome free SVG、echarts.min.js 内网镜像
- 开发期基准工具：官方 kimi-slides CLI（仅内部流水线调用，分发前确认授权）

---

## 附录 A：与官方能力对照表

| 官方能力 | 本方案 | 状态 |
|---|---|---|
| check | pptd-tools check | M1 |
| screenshot | pptd-tools shot | M2–M3 |
| convert | pptd-tools convert | M5（可选） |
| pptd → PPTX | 前置评估渲染器 | M6（二期） |
| GUI 编辑器 | 不做，对话迭代替代 | 明确排除 |
| 字体 CDN | 内网字体注册表 | M2 |
