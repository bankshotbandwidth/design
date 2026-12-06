# kimi-slides PPT 制作技能包

Kimi Work 内置的 PPT / 设计图纸（pptd）技能，当前安装版本的整体归档，用于内部参照与二次开发评估。

## 目录结构

```
kimi-slides/            # 技能包（提示词与规范资产，模型侧使用）
├── SKILL.md            # 技能入口：工作流程与交付规范
├── reference/          # pptd 格式规范、CLI 用法、设计指南、场景模板等
└── scripts/            # 辅助脚本

cli/                    # CLI 运行时（Windows x64，check / screenshot / convert）
├── kimi-slides         # bash 启动器
└── kimi-tools/
    ├── kimi-slides.exe # 编译后的 CLI 二进制（v2.2.18）
    └── fonts/          # 26 个内置字体（渲染回退用）
```

## 说明

- 技能包与 CLI 均为 Moonshot AI 的产品资产，本仓库仅作内部评估用途；对外分发或商用前需确认授权。
- CLI 提供三个命令：`check`（校验 pptd）、`screenshot`（渲染 PNG）、`convert`（PPTX → pptd）；**不含** pptd → PPTX 导出。
- 相关内部评估文档：[`docs/pptd-renderer-tech-assessment.md`](docs/pptd-renderer-tech-assessment.md)（pptd → PPTX 自研渲染器评估）、[`docs/kimi-design-reimpl-dev-doc.md`](docs/kimi-design-reimpl-dev-doc.md)（整套能力的 Python 复刻版设计开发文档）。
