# pptd → PPTX 自研渲染器技术评估

> 用途：内部 agent 产品「AI 生成 PPT」能力立项参考
> 前提：编排闭环（模型生成 → 校验 → 回喂修复）与跨平台运行环境由内部自行满足，本评估只覆盖渲染器本身
> 日期：2026-12-03

---

## 1. 背景与问题定义

「图纸路线」的链路为：大模型生成 pptd 图纸（YAML）→ CLI 校验修复 → 渲染为 PPTX。

经实测，kimi-slides CLI（v2.2.18）仅提供三个命令：

| 命令 | 方向 | 内部可用性 |
|---|---|---|
| `check` | 校验/自动修复 pptd | ✅ 可直接作为质量门 |
| `screenshot` | pptd → PNG 预览 | ✅ 可直接用于产品预览 |
| `convert` | PPTX → pptd（单向） | ✅ 支持「改旧 PPT」场景 |
| （不存在） | **pptd → PPTX** | ❌ **本评估要补的缺口** |

现有 Kimi Work 产品中，pptd → PPTX 由其桌面客户端编辑器完成，不在可分发的资产包内。因此内部落地必须自研该环节，或改变交付形态（见 §7 备选方案）。

## 2. pptd 格式架构速览

```
project/
  deck.pptd        # 主入口：version / size / theme / customFonts / pages 列表
  pages/*.page     # 每页一个文件：pageType / background / elements / animations
  media/           # 图片资源（相对路径引用）
```

关键设计事实（均来自格式定义文档）：

- **坐标系**：px 单位，1px = 1pt（72 PPI），原点左上。16:9 推荐 `[1280, 720]` 或 `[960, 540]`
- **元素共 7 种**：`text` / `shape` / `line` / `image` / `icon` / `table` / `chart`
- **主题系统**：`colors` / `textStyles` / `tableStyles` 三级 token，元素内以 `$key` 引用
- **文本样式继承链 5 级**：富文本标签 → span 内联 → p 段落 → content 字段 → textStyle 主题引用 → 默认值
- **表格样式继承链 8 级**：单元格内联 → textStyle → 行类别（首行/末行）→ 列类别 → 交替行 → 全表基线 → 默认值，另有 `rowOverColumn` 仲裁规则
- **形状库 177 种**预设几何（OOXML prstGeom 同名）+ `custom` 自定义 SVG 路径
- **图表 13 种**：bar / line / area / scatter / bubble / candlestick / pie / radar / waterfall / heatmap / treemap / sunburst / sankey
- **动画 24 种效果** × 3 种触发方式，页级编排

## 3. 元素映射表（pptd → OOXML / python-pptx）

实现建议基于 python-pptx 打底，覆盖不到处直接写 OOXML XML。

| pptd 元素 | OOXML 对应物 | python-pptx 覆盖度 | 主要难点 | 建议分期 |
|---|---|---|---|---|
| text 文本框 | `p:sp` + `a:txBody` | ✅ 原生 | 富文本标签（p/span/strong/em/u/s/sup/sub/a/ul/ol）映射 run/段落属性；5 级样式继承合并 | P0 |
| — LaTeX 公式 `\(...\)` | OMML (`a:m`) | ❌ | LaTeX→OMML 转换 | P2，可降级为斜体文本 |
| — 文字渐变/阴影 | `a:gradFill` / `a:effectLst` on runs | ❌ 需手写 XML | 渐变角度换算 | P1 |
| shape 形状 | `p:sp` + `a:prstGeom` | ✅ 大部分（MSO_SHAPE 枚举） | 177 种形状逐一核对枚举名；`adjustments` 参数顺序 | P0（先覆盖常用 30 种） |
| — custom 自定义路径 | `a:custGeom` | ❌ 需手写 XML | SVG path（M/L/H/V/C/S/Q/A/Z）→ OOXML path 命令 | P2 |
| — flip / rotation | `flipH/flipV/rot` 属性 | ✅ | 角度单位换算（60000 分之一度） | P0 |
| line 线条 | `p:cxnSp` / 自由曲线 | ⚠️ 部分 | bezier 控制点 → `a:cubicBezTo`；箭头（arrow/stealth/diamond/oval）→ `a:tailEnd/headEnd` | P1 |
| image 图片 | `p:pic` | ✅ 原生 | `crop`（比例裁剪）→ `a:srcRect`；`cropShape` → 裁剪几何；fit 三模式语义 | P0 |
| icon 图标 | FontAwesome 7 free | — | 两种实现：构建期 SVG→PNG 光栅化（简单，推荐）或转矢量 freeform（保真） | P1（光栅化） |
| table 表格 | `a:tbl` | ✅ 原生 | **最复杂**：8 级样式链合并、`rowSpan/colSpan` 合并区跳格、BorderSpec 四边独立（含 null 清除语义）、rowOverColumn 仲裁 | P1 |
| chart 图表 | `graphicFrame` + chart part | ⚠️ 常见类型 | bar/line/area/pie/scatter/radar 可映射；**treemap/sunburst/sankey/heatmap/waterfall 需手写 chart XML** | P1 常见 6 种，P2 其余 |
| — 系列样式继承 | seriesDefaults 一层浅合并 | — | 合并规则本身简单，注意数组整体替换语义 | 随图表 |
| background 背景 | `p:bg` | ⚠️ | 纯色简单；渐变 stops/angle 换算；图片背景 | P0 纯色，P1 渐变 |
| customFonts | 嵌入字体 `fntdata` | ❌ | **建议不嵌入**：改为在渲染/使用环境预装字体，或回落到系统字体映射表 | 裁剪掉 |
| animations 动画 | `p:timing` | ❌ | 时间轴 XML 极其繁琐 | P2 或整体裁剪 |

## 4. 核心实现件：样式解析器

整个渲染器最该先写的不是任何元素，而是一个**通用样式 resolve 函数**：

```
resolve(element) = merge(默认值 ← 主题引用 ← content 字段 ← 段落样式 ← 内联样式 ← 富文本标签)
```

- 文本 5 级链、表格 8 级链、图表 3 级链共用同一套合并语义（就近覆盖、数组整体替换）
- `$token` 主题引用在解析期一次性展开
- 这一块做对了，七种元素的样式处理全部受益；做错了，每个元素都会出样式 bug

## 5. 分期方案与工作量估算

以 1 名熟悉 OOXML 的高级工程师全情投入估算（含单元测试，不含联调 buffer）：

| 阶段 | 范围 | 覆盖场景 | 工作量 |
|---|---|---|---|
| **P0 · MVP** | 样式解析器、text（不含公式/渐变）、shape 常用 30 种、image、纯色背景、主题系统、页面骨架 | 商务汇报/培训类 deck 的 80%（本次三份样稿中的路线一、路线三全部页面仅用此范围即可还原，除少数图标与线条） | 4–6 周 |
| **P1 · 完整阅读体验** | table 全量（合并/边框/样式链）、chart 常见 6 种、icon 光栅化、line、渐变（填充/文字/背景）、shape 补全 177 种 | 数据报告、咨询风格 deck | 3–4 周 |
| **P2 · 高阶特性** | 高级图表 5 种、动画、LaTeX、custGeom、图标矢量化 | 复杂可视化、发布会 deck | 4–6 周 |

**总计约 11–16 人周**。若采用「P0 上线 → 收集真实 badcase → 排 P1/P2」的滚动策略，首期 4–6 周即可让内部产品跑通完整链路。

### 质量保障内建管线

```
模型生成 pptd → kimi-slides check（质量门，必须零 Error）
              → 自研渲染器 → PPTX
              → LibreOffice 无头模式转 PNG → 与 kimi-slides screenshot 输出做视觉 diff 回归
```

视觉 diff 以 CLI 的 screenshot 为基准真值（ground truth），允许像素级差异，用结构相似度（SSIM）设阈值告警。

## 6. 风险清单

| 风险 | 等级 | 缓解 |
|---|---|---|
| 与 Kimi 编辑器渲染效果不一致 | 中 | 目标定为「语义无损」而非像素一致；视觉 diff 回归兜底 |
| 表格样式链实现出错 | 中 | 它是唯一的 8 级链，单独写充分单测，用 `check` 通过的真实 deck 做测试集 |
| 字体缺失导致版式跑掉 | 中 | 渲染环境预装字体包；维护「CDN 字体 → 系统字体」回落映射表 |
| 模型生成的图纸越界/溢出 | 低 | check 的 TextOverflow/BoundsOutside 已覆盖；作为硬性质量门 |
| 字体商用授权 | 低 | 思源宋体 OFL、MiSans 免费商用；站酷系/阿里妈妈系逐一过法务 |
| kimi-slides CLI 分发授权 | 中 | 仅内部流水线调用、不随产品分发给客户，通常风险可控；对外分发前需确认 Moonshot 许可 |

## 7. 备选方案对比（决策用）

| 方案 | 首期工作量 | 产物质量 | 对模型要求 | 长期可维护性 |
|---|---|---|---|---|
| **A. 自研 pptd 渲染器（本评估）** | 4–6 周 | 高（有校验门） | 中（YAML 结构化输出） | 高（格式稳定、语义清晰） |
| B. 模型直接写 python-pptx 代码 | ≈0（提示词工程） | 中低（无校验兜底，代码易错） | 高 | 低（每次生成都是自由代码） |
| C. 模型写 HTML → 截图/打印转 PPTX | 1–2 周 | 中（视觉好但不可编辑） | 高（前端能力） | 中 |
| D. 只交付 PNG 预览，不出 PPTX | ≈0（CLI 已有 screenshot） | 不可编辑 | 中 | — |

**推荐 A**：pptd 格式定义本身是该路线最有价值的资产——它把「PPT 该长什么样」约束成了一份低熵中间语言，模型犯错空间小、校验器能兜底、渲染器只需实现一次。B/C 看似省工，实则把确定性让渡给了模型自由度，质量不可控。

## 8. 结论

- 缺口明确且边界清晰：只有 pptd → PPTX 一个方向要实现
- 首期 4–6 周可覆盖 80% 业务场景，建议立项
- 格式文档（pptd.md）可直接作为开发规范，无需逆向
