# 几何与函数矢量配图（EMF）

使用随技能提供的纯标准库 Python 脚本 [figure.py](../scripts/figure.py)，可将声明式 JSON 图形描述编译为 Windows 增强型图元文件（`.emf`，纯矢量，任意缩放无锯齿），并通过剪贴板（`CF_ENHMETAFILE`）直接粘贴进 EduEditor 的「文字页」或「绘图页」，保存为 `.wsd` 后仍保持清晰矢量显示。

- 坐标单位为毫米（mm），$y$ 轴向上。支持通过 JSON `"width_mm"` 或 `--width-mm` 归一化物理宽度，同时保持文字恒为五号字（3.6 mm）、线宽恒为 0.25 mm。
- 实线、虚线（含斜二测立体图被遮挡的棱、高线、辅助线）、向量实心箭头、空心点 `open_dot`、扇形/弓形、半虚线椭圆、直角符号、角度弧线、多边形填充与矢量斜线阴影均按精确几何计算生成。
- 标注支持 `Times New Roman` 斜体字母、正体数字/三角函数名与下标/上标/撇号（`A_1`、`x^2`、`A'`）、上下排分式（`«π|2»` 或 `\frac{9}{4}`）、带横线根式（`√{3}` / `\sqrt{3}`）、向量顶箭头（`\vec{AB}`）以及宋体中文标注。
- **自动防重合与留白遮罩**：内置 24 方向多半径碰撞避让求解器，自动推开压线/压曲线/互叠标注；当标注位于斜线阴影内部时自动添加底色留白遮罩（halo），并支持 `--strict` 零碰撞校验。

## 命令用法

```powershell
python "<skill>\scripts\figure.py" "<spec.json>" --out "<fig.emf>" --paste [--wrap inline|right|left] [--width-mm 48] [--strict] [--title "Editer - [新建文档1]"]
```

- `--wrap inline`（默认）：嵌入型插图，粘贴后自动单击正文页右侧空白区一次以退出活动图形容器（严禁双击以免触发缩放）。
- `--wrap right`（**左文右图**）：粘贴后自动按 `Space` 打开容器「属性」，设为「左绕型 + 右侧对齐」并退出容器（默认最大宽 48 mm 以避免挤压题干）；`--wrap left` 为左图右文（「右绕型 + 左侧对齐」）。
- `--strict`：若存在任何无法避开的标注与线条/标注碰撞，返回非零退出码并输出告警。

## 内置立体几何与圆锥曲线预设

| `preset` | 图形 | 默认要素与虚线 | 常用参数 |
| --- | --- | --- | --- |
| `polyhedron` | **任意凸多面体（自动消隐）** | 按 3D 顶点与面片自动计算外法线，区分可见实线与被遮挡虚线 | `vertices`, `faces`, `yaw`, `pitch`, `midpoints`, `interp`, `sections` |
| `cube` / `cuboid` | 正方体 / 长方体 | $A,B,C,D,A_1,B_1,C_1,D_1$；$AD,DC,DD_1$ 虚线 | `a`, `b`, `c`, `labels` |
| `pyramid` | 正四棱锥 | $P\text{-}ABCD$；$AD,DC,PD$ 虚线 | `a`, `h`, `height: true`（加中心 $O$ 与虚线高 $PO$） |
| `tetrahedron` | 三棱锥 | $P\text{-}ABC$；后底棱 $AC$ 虚线 | `a`, `h`, `labels` |
| `prism3` | 三棱柱 | $ABC\text{-}A_1B_1C_1$；后底棱 $AC$ 虚线 | `a`, `h`, `labels` |
| `cylinder` / `cone` | 圆柱 / 圆锥 | 底面半虚线椭圆、实线母线、虚线轴/高 | `r`, `h`, `labels` |
| `sphere` | 球体 | 外圆实线、赤道半虚线椭圆、球心 $O$ | `r`, `labels` |
| `ellipse_axes` | 椭圆（解析几何） | 坐标系、椭圆、焦点 $F_1,F_2$ | `a`, `b`, `axes`, `foci` |
| `hyperbola` | 双曲线（解析几何） | 坐标系、双支、虚线渐近线、焦点 $F_1,F_2$ | `a`, `b`, `xmax`, `axes`, `asymptotes`, `foci` |
| `parabola` | 抛物线（解析几何） | 坐标系、$y^2=2px$、焦点 $F$、虚线准线 $l$ | `p`, `xmax`, `axes`, `focus`, `directrix` |

## 支持的平面几何、阴影与函数元素（`items`）

| `type` | 作用 | 字段 |
| --- | --- | --- |
| `seg` | 线段 / 向量箭头 | `from`, `to`, 可选 `style: "dashed"`, `arrow: "end"\|"start"\|"both"`, `arrow_style: "filled"\|"open"` |
| `poly` | 折线/多边形（可填充/斜线） | `pts: [...]`, 可选 `closed`, `style: "dashed"`, `fill`（`true` 或 `"#E6E6E6"`）, `hatch`（`true` 或 `{"angle":45,"spacing":2.0}`） |
| `circle` / `ellipse` | 圆 / 椭圆（可填充/斜线） | `center`, `r` 或 `rx`/`ry`, 可选 `half_dashed`, `fill`, `hatch` |
| `sector` | 扇形 / 弓形 | `center`, `r`, `start`, `end`, 可选 `mode: "sector"\|"segment"`, `fill`, `hatch` |
| `area` | 函数曲线围成阴影区域 | `xmin`, `xmax`, `expr`（上界）, 可选 `expr2`（下界，默认 `"0"`）, `scale_x`, `scale_y`, `fill`, `hatch`, `outline` |
| `arc` | 圆弧 | `center`, `r`, `start`, `end`（角度制，逆时针） |
| `right_angle` / `angle` | 直角符号 / 角度弧 | `at`, `p1`, `p2`, 可选 `size` / `r`, `text` |
| `dot` / `open_dot` | 实心点 / 分段函数空心点 | `at`, `open_dot` 可选 `r` |
| `axes` | 平面直角坐标系 | `xmin`, `xmax`, `ymin`, `ymax`, `xticks`/`yticks`（支持数字或 `[坐标, "«π\|2»"]`） |
| `curve` | 函数曲线 | `expr`, `xmin`, `xmax`, 可选 `ylim`, `scale_x`, `scale_y` |
| `label` / `text` | 数学/文字标注 | `at`, `text`（支持 `«a\|b»`、`√{3}`、`\vec{AB}`、`x^2`、`A_1`）, 可选 `offset` |

## 新增功能 JSON 示例

### 1. 旋转正方体截面（自动消隐 + 矢量斜线阴影）

```json
{
  "preset": "polyhedron",
  "yaw": 12,
  "vertices": {
    "A": [0, 0, 0], "B": [28, 0, 0], "C": [28, 28, 0], "D": [0, 28, 0],
    "A_1": [0, 0, 28], "B_1": [28, 0, 28], "C_1": [28, 28, 28], "D_1": [0, 28, 28]
  },
  "faces": [
    ["A", "B", "C", "D"], ["A_1", "B_1", "C_1", "D_1"],
    ["A", "B", "B_1", "A_1"], ["B", "C", "C_1", "B_1"],
    ["C", "D", "D_1", "C_1"], ["D", "A", "A_1", "D_1"]
  ],
  "midpoints": { "M": ["A_1", "B_1"], "N": ["B_1", "C_1"] },
  "sections": [
    { "pts": ["M", "N", "C", "A"], "fill": "#EBEBEB", "hatch": { "angle": 45, "spacing": 2.2 }, "style": "dashed" }
  ]
}
```

### 2. 定积分阴影面积与分式刻度

```json
{
  "items": [
    { "type": "axes", "xmin": -4, "xmax": 32, "ymin": -5, "ymax": 18, "xticks": [[12.566, "«π|2»"], [25.132, "π"]] },
    { "type": "area", "xmin": 0, "xmax": 3.14159, "expr": "sin(x)", "scale_x": 8.0, "scale_y": 12.0, "fill": "#EFEFEF", "hatch": true },
    { "type": "curve", "expr": "sin(x)", "xmin": -0.3, "xmax": 3.5, "scale_x": 8.0, "scale_y": 12.0 }
  ]
}
```
