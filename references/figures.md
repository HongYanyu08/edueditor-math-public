# 几何与函数矢量配图（EMF）

使用随技能提供的纯标准库 Python 脚本 [figure.py](../scripts/figure.py)，可将声明式 JSON 图形描述编译为 Windows 增强型图元文件（`.emf`，纯矢量，任意缩放无锯齿），并通过剪贴板（`CF_ENHMETAFILE`）直接粘贴进 EduEditor 的「文字页」或「绘图页」，保存为 `.wsd` 后仍保持清晰矢量显示。

- 坐标单位为毫米（mm），$y$ 轴向上。
- 实线、虚线（含斜二测立体图被遮挡的棱、高线、辅助线）、半虚线椭圆（圆柱/圆锥/球体底面与赤道）、直角符号、角度弧线均按精确几何计算生成。
- 顶点与标注字母自动采用 `Times New Roman` 斜体，下标数字（如 `A_1`、`O_1`、`B_{1}`）自动正体缩排，中文标注自动使用宋体。

## 命令用法

```powershell
python "<skill>\scripts\figure.py" "<spec.json>" --out "<fig.emf>" --paste --title "Editer - [新建文档1]"
```

- 不加 `--paste` 时仅生成 `.emf` 文件，可用于先渲染预览图核对再插入。
- `--title` 可选；省略时默认匹配当前唯一打开的 `Editer - [...]` 窗口。
- **连续粘贴多张图注意事项**：在 EduEditor「文字页」中执行 `Ctrl+V` 后，新粘贴的图形容器默认处于活动状态（绘图模式）。此时按空格键会打开「属性」对话框，直接再粘贴会叠进同一容器。`figure.py --paste` 会在粘贴后自动单击正文页右侧空白区一次以退出活动容器并回到文字输入模式（严禁双击空白区，否则会触发页面缩放）；如需并排两张图，建议每行最多放 2 张（每张宽约 5–6 cm），中间用空格隔开，行间用 `Enter` 换行。

## 内置立体几何预设（斜二测画法）

| `preset` | 图形 | 默认顶点与虚线 | 常用参数 |
| --- | --- | --- | --- |
| `cube` | 正方体 | $A,B,C,D,A_1,B_1,C_1,D_1$；被遮挡棱 $AD,DC,DD_1$ 为虚线 | `a`（默认 30）、`labels` |
| `cuboid` | 长方体 | 同 `cube` | `a`、`b`、`c`、`labels` |
| `pyramid` | 正四棱锥 | $P\text{-}ABCD$；被遮挡棱 $AD,DC,PD$ 为虚线 | `a`、`h`、`height: true`（自动加底面中心 $O$、对角线与虚线高 $PO$） |
| `tetrahedron` | 三棱锥 | $P\text{-}ABC$；后底棱 $AC$ 为虚线 | `a`、`h`、`labels` |
| `prism3` | 三棱柱 | $ABC\text{-}A_1B_1C_1$；后底棱 $AC$ 为虚线 | `a`、`h`、`labels` |
| `cylinder` | 圆柱 | 下底半虚线椭圆、上底实线椭圆、虚线轴 $OO_1$ | `r`、`h`、`labels` |
| `cone` | 圆锥 | 底面半虚线椭圆、实线母线、虚线高 $PO$ | `r`、`h`、`labels` |
| `sphere` | 球体 | 外圆实线、赤道半虚线椭圆、球心 $O$ | `r`、`labels` |

所有预设都支持同时在 `points`、`items`、`label_dirs` 中追加辅助点、辅助虚线（如中点连线、截面、垂足直角符号等）。

## 支持的平面几何与函数元素（`items`）

| `type` | 作用 | 字段 |
| --- | --- | --- |
| `seg` | 线段 | `from`, `to`, 可选 `style: "dashed"` |
| `poly` | 折线/多边形 | `pts: [...]`, 可选 `closed: true/false`, `style: "dashed"` |
| `circle` | 圆 | `center`, `r`, 可选 `style: "dashed"` |
| `ellipse` | 椭圆 / 半虚线椭圆 | `center`, `rx`, `ry`, 可选 `half_dashed: true` 或 `style: "dashed"` |
| `arc` | 圆弧 | `center`, `r`, `start`, `end`（角度制，逆时针） |
| `right_angle` | 直角符号 $\urcorner$ | `at`, `p1`, `p2`, 可选 `size`（默认 2.2） |
| `angle` | 角度弧与标注 | `at`, `p1`, `p2`, 可选 `r`, `text`（如 `"θ"`、`"60°"`） |
| `dot` | 实心点（圆心/垂足/动点） | `at` |
| `axes` | 平面直角坐标系 | `xmin`, `xmax`, `ymin`, `ymax`, 可选 `xticks`, `yticks`, `x_label`, `y_label`, `origin` |
| `curve` | 函数曲线 | `expr`（如 `"x**2 - 1"`、`"sin(x)"`）, `xmin`, `xmax`, 可选 `ylim`, `scale_x`, `scale_y` |
| `label` / `text` | 自定义文字/公式标注 | `at`, `text`, 可选 `offset: [dx, dy]` |

顶点的自动标注可通过 `auto_labels: false` 关闭、通过 `hide_labels: ["..."]` 隐藏指定点，或通过 `label_dirs: {"A": [-1, -0.5]}` 精确微调标注方向，避免与线条重叠。

## 常用 JSON 示例

### 1. 正方体 $ABCD\text{-}A_1B_1C_1D_1$

```json
{
  "preset": "cube",
  "a": 32
}
```

### 2. 正四棱锥 $P\text{-}ABCD$（带高 $PO$ 与底面对角线）

```json
{
  "preset": "pyramid",
  "a": 32,
  "h": 34,
  "height": true
}
```

### 3. 平面三角形 + 虚线高线 + 直角符号 + 角标

```json
{
  "points": { "B": [0, 0], "C": [42, 0], "A": [14, 28], "D": [14, 0] },
  "items": [
    { "type": "poly", "pts": ["A", "B", "C"] },
    { "type": "seg", "from": "A", "to": "D", "style": "dashed" },
    { "type": "right_angle", "at": "D", "p1": "A", "p2": "C", "size": 2.4 },
    { "type": "angle", "at": "B", "p1": "C", "p2": "A", "r": 5.5, "text": "θ" }
  ],
  "label_dirs": { "A": [0, 1], "B": [-0.85, -0.6], "C": [0.85, -0.6], "D": [0, -1] }
}
```

### 4. 圆与切线、弦、直角符号

```json
{
  "points": { "O": [0, 0], "A": [-12.8, 9.6], "B": [12.8, 9.6], "T": [9.6, -12.8], "P": [26.6, 0] },
  "items": [
    { "type": "circle", "center": "O", "r": 16 },
    { "type": "dot", "at": "O" },
    { "type": "seg", "from": "A", "to": "B" },
    { "type": "seg", "from": "O", "to": "T", "style": "dashed" },
    { "type": "seg", "from": "P", "to": "T" },
    { "type": "seg", "from": "P", "to": "O", "style": "dashed" },
    { "type": "right_angle", "at": "T", "p1": "O", "p2": "P", "size": 2.4 }
  ],
  "label_dirs": { "O": [-0.9, -0.5], "A": [-0.85, 0.7], "B": [0.85, 0.7], "T": [0.15, -1], "P": [1, 0.1] }
}
```
