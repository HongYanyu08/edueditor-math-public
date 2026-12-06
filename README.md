# edueditor-math

用于在 Windows 上的 EduEditor（EduEditer V208）中录入、排版、配图与核对数学题的个人技能。保留原生方程组、分式、根式、上下标与矢量图元，输出可继续编辑的 `.wsd` 文件。

## 安装

将整个仓库克隆到 Codex 的个人技能目录：

```powershell
$configRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skillsDir = Join-Path $configRoot 'skills'
New-Item -ItemType Directory -Force -Path $skillsDir | Out-Null
git clone https://github.com/HongYanyu08/edueditor-math-public.git (Join-Path $skillsDir 'edueditor-math')
```

如果 `edueditor-math` 目录已存在，请先备份已有版本，不要直接覆盖。

## 使用

在 Codex 中调用 `$edueditor-math`，附上题稿并说明要新建文档还是修改现有稿件。默认中文用宋体、数字用 Times New Roman，句末用半角点 `.`，非严格不等号从「符号」栏选斜式 `⩾` 和 `⩽`。闭区间的方括号 `[`、`]` 直接用键盘输入，不用括号模板。

- [SKILL.md](SKILL.md)：手工录入、字体设置、版式、配图、保存和复核流程。
- [自动录入指南](references/automation.md)：PowerShell 5.1 / 7 批量录入脚本（支持 `-InitFont` 一键宋体与 `Times New Roman`、`-SavePath` 自动保存、 `@isystem`、`@line`、根式/绝对值/常用符号及 `@figure[right]` 图文混排）。
- [几何与函数矢量配图指南](references/figures.md)：使用 `scripts/figure.py` 生成平面/立体几何（含标注零重合避让、阴影留白遮罩、`--width-mm` 尺寸控制、`polyhedron` 自动消隐、圆锥曲线、扇形/空心点/向量箭头）与函数矢量图（EMF）并直接粘贴进 EduEditor。
- [示例题稿](references/sample.txt)：可用于脚本的 `-CheckOnly` 校验，不操作窗口。

自动录入依赖已验证的 V208 工具栏布局，仅建议在准备好的空白文字页使用。脚本不自动保存文档；录入后请核对页面、保存为 `.wsd`，再重新打开检查公式。续行等号对齐以及不匹配的界面布局请用手工流程。
