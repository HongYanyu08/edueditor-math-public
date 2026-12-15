# PowerShell 自动录入

兼容 Windows PowerShell 5.1（`powershell.exe`，需 `-ExecutionPolicy Bypass`）与 PowerShell 7（`pwsh`）；`scripts/enter.ps1` 与 `scripts/ui.ps1` 均以 UTF-8 BOM 保存。脚本发送按键并点 EduEditer 自带的工具栏，不把公式作为外部纯文本粘贴。

## 准备与执行

1. 仅打开一个 EduEditer V208 实例。将主显示器设为已验证的布局：分辨率 `2560×1600`，工作区 `(0,0)` 至 `2560×1528`。最大化软件，确保完整显示「文字」「公式」「符号」栏，文档缩放 `100%`。坐标与工具栏布局有关；分辨率相同但界面布局不同时也不要运行。
2. 新建空白「文字页」，将光标放在文档起点并切到英语（美国）键盘。运行脚本时加 `-InitFont` 可自动通过「样式 → 文字 → 快速配置…」将数学字体设为 `Times New Roman`，并取消「自动」、切到「常规」、将中文字体设为「宋体」。运行期间不要点击其他地方、拖动窗口或切换标签页。
3. 将题稿保存成 UTF-8 文本。先运行 `-CheckOnly` 校验语法（含 `--strict` 配图标注零重合检查，不会操作窗口）；正式运行时填写目标文档的准确窗口标题（例如 `Editer - [新建文档7]`）；可选 `-SavePath "xxx.wsd"`（加 `-Overwrite` 可覆盖）在录入后自动另存为 `.wsd`，`-AuditImage` 可选保存核对截图。

```powershell
$configRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skill = Join-Path $configRoot 'skills\edueditor-math'
$scriptPath = Join-Path $skill 'scripts\enter.ps1'
$draft = Join-Path $skill 'references\sample.txt'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $scriptPath -InputPath $draft -CheckOnly
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $scriptPath -InputPath $draft -ExpectedTitle 'Editer - [新建文档7]' -InitFont -SavePath '.\output.wsd' -Overwrite -AuditImage '.\edueditor-audit.png'
```

注意：脚本只检查目标窗口标题与若干界面条件，不检查文档是否为空或光标是否在起点。若中途报错，先检查已录入的部分，不要在有内容的页面重新跑整稿。录入后请逐行核对，再手动保存 `.wsd`。

## 题稿写法

- 一行题稿对应一个段落，空白行保留。中文和 `，.；：、？！“”‘’（）【】《》—…` 走常规模式。句末写半角点 `.`，旧稿中的 `。` 也会录成 `.`。
- **上标、下标与分式**：用 `^2`、`^n`、`^{a+b}` 写上标；用 `_1`、`_{n-1}` 写下标；用 `«分子|分母»` 或 `\frac{分子}{分母}` 写分式（含绝对值或嵌套繁分式时请用 `\frac{...}{...}`）。
- **根式、绝对值与向量顶箭头**：用 `√(expr)` 写平方根、`√[3](expr)` 写 N 次根式、`vec(AB)` 写顶部右箭头向量（`\overrightarrow{AB}`）、`overline(expr)` 写顶线、`|expr|` 写配对绝对值。
- **括号与区间**：`()` 创建原生小括号；`[]` 直接发送 ASCII 方括号（如闭区间 `[0,«π|2»]`）。
- **方程组**：
  - 行内方程组：`@isystem{式1;式2;式3}`（用 `;` 分隔 2 行或以上等式，录完自动退出括号继续同一段文字）。
  - 独立成段方程组：`@system` 独占一行，后接三行非空等式。
- **答题空位**：`@line` 生成连续下划线空位（`Ctrl+U` + 全角空格 + `Ctrl+U`，可写 `@line[6]` 指定宽度），`@blank` 仅留白不加线。
- **图文混排插图**：`@figure spec.json` 嵌入插图并换行；`@figure[right] spec.json` 自动设为「左绕型 + 右侧对齐」（左文右图），紧随其后的题干段落会自动环绕在图左侧；`@figure[left] spec.json` 为左图右文。
- **原生符号**：支持 `≠ ≡ ≈ ± ∓ ⩽ ⩾ ≤ ≥ × ÷ · ∞ ∝ ° △ ⊙ ⊥ ∥ ∠ ∽ ≌ ∈ ∉ ∪ ∩ ⊂ ⊃ ⊆ ⊇ ∅ α β γ δ ε ζ η θ λ μ π ρ σ τ φ ω`（旧式 `≤`/`≥` 自动转斜式 `⩽`/`⩾`）。
