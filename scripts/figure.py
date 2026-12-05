"""EduEditor 几何/函数图生成器：JSON 描述 -> 增强型图元文件 (EMF)，可选直接粘贴进 EduEditor。

用法：
  python figure.py spec.json --out fig.emf [--paste] [--wrap inline|right|left] [--title "Editer - [新建文档1]"]

坐标单位为毫米，y 轴向上。所有线条（含虚线、曲线、椭圆、剖面阴影线）都按折线/线段手工生成，
保证任何程序打开 EMF 都显示一致。支持多边形填充与斜线阴影、圆锥曲线预设、分式/根号/向量标注，
以及任意凸多面体（含斜二测旋转与截面）自动遮挡消隐（HLR）。
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import math
import sys
import time

gdi32 = ctypes.windll.gdi32
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

HDC = HGDIOBJ = HANDLE = ctypes.c_void_p


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _sig(fn, res, *args):
    fn.restype = res
    fn.argtypes = list(args)


_sig(user32.GetDC, HDC, wt.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, wt.HWND, HDC)
_sig(user32.GetForegroundWindow, wt.HWND)
_sig(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_sig(user32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(RECT))
_sig(user32.SetCursorPos, wt.BOOL, ctypes.c_int, ctypes.c_int)
_sig(gdi32.GetDeviceCaps, ctypes.c_int, HDC, ctypes.c_int)
_sig(gdi32.CreateEnhMetaFileW, HDC, HDC, wt.LPCWSTR, ctypes.POINTER(RECT), wt.LPCWSTR)
_sig(gdi32.CloseEnhMetaFile, HANDLE, HDC)
_sig(gdi32.DeleteEnhMetaFile, wt.BOOL, HANDLE)
_sig(gdi32.CopyEnhMetaFileW, HANDLE, HANDLE, wt.LPCWSTR)
_sig(gdi32.CreatePen, HGDIOBJ, ctypes.c_int, ctypes.c_int, wt.DWORD)
_sig(gdi32.CreateSolidBrush, HGDIOBJ, wt.DWORD)
_sig(gdi32.SelectObject, HGDIOBJ, HDC, HGDIOBJ)
_sig(gdi32.DeleteObject, wt.BOOL, HGDIOBJ)
_sig(gdi32.GetStockObject, HGDIOBJ, ctypes.c_int)
_sig(gdi32.Polyline, wt.BOOL, HDC, ctypes.POINTER(POINT), ctypes.c_int)
_sig(gdi32.Polygon, wt.BOOL, HDC, ctypes.POINTER(POINT), ctypes.c_int)
_sig(gdi32.Ellipse, wt.BOOL, HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
_sig(gdi32.CreateFontW, HGDIOBJ, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.LPCWSTR)
_sig(gdi32.SetBkMode, ctypes.c_int, HDC, ctypes.c_int)
_sig(gdi32.SetTextColor, wt.DWORD, HDC, wt.DWORD)
_sig(gdi32.SetTextAlign, wt.UINT, HDC, wt.UINT)
_sig(gdi32.TextOutW, wt.BOOL, HDC, ctypes.c_int, ctypes.c_int, wt.LPCWSTR, ctypes.c_int)
_sig(gdi32.GetTextExtentPoint32W, wt.BOOL, HDC, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(SIZE))
_sig(user32.OpenClipboard, wt.BOOL, wt.HWND)
_sig(user32.EmptyClipboard, wt.BOOL)
_sig(user32.SetClipboardData, HANDLE, wt.UINT, HANDLE)
_sig(user32.CloseClipboard, wt.BOOL)

LINE_W_MM = 0.25
HATCH_W_MM = 0.14
DASH_MM, GAP_MM = 1.6, 1.1
FONT_MM = 3.6          # 约五号字
SUB_SCALE = 0.62
FRAC_SCALE = 0.78
LABEL_GAP_MM = 2.4
DEFAULT_FILL_HEX = "#E6E6E6"


def parse_colorref(val):
    """把 true 或 '#RRGGBB' 转为 Win32 COLORREF (0x00BBGGRR)。"""
    if val is True:
        val = DEFAULT_FILL_HEX
    s = str(val).strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"颜色格式应为 #RRGGBB，收到: {val!r}")
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    return r | (g << 8) | (b << 16)


# ---------------------------------------------------------------- 几何工具
def dash_polyline(pts, dash=DASH_MM, gap=GAP_MM):
    """把折线按弧长切成若干实线小段。"""
    out, cur, draw, left = [], [pts[0]], True, dash
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = math.hypot(x2 - x1, y2 - y1)
        pos = 0.0
        while seg - pos > 1e-9:
            step = min(left, seg - pos)
            pos += step
            t = pos / seg
            p = (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            left -= step
            if draw:
                cur.append(p)
            if left <= 1e-9:
                if draw and len(cur) > 1:
                    out.append(cur)
                draw = not draw
                left = dash if draw else gap
                cur = [p]
    if draw and len(cur) > 1:
        out.append(cur)
    return out


def hatch_polygon(pts, angle=45.0, spacing=2.0):
    """用扫描线奇偶裁剪在任意多边形内生成矢量斜线阴影线段。"""
    if len(pts) < 3:
        return []
    poly = pts[:-1] if pts[0] == pts[-1] else list(pts)
    if len(poly) < 3:
        return []
    rad = math.radians(-angle)
    ca, sa = math.cos(rad), math.sin(rad)
    rot = [(x * ca - y * sa, x * sa + y * ca) for x, y in poly]
    ys = [p[1] for p in rot]
    ymin, ymax = min(ys), max(ys)
    segs = []
    cb, sb = math.cos(-rad), math.sin(-rad)
    k0 = int(math.floor(ymin / spacing)) + 1
    k1 = int(math.ceil(ymax / spacing)) - 1
    for k in range(k0, k1 + 1):
        y = k * spacing
        xs = []
        n = len(rot)
        for i in range(n):
            x1, y1 = rot[i]
            x2, y2 = rot[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for j in range(0, len(xs) - 1, 2):
            xa, xb = xs[j], xs[j + 1]
            if xb - xa > 1e-4:
                p1 = (xa * cb - y * sb, xa * sb + y * cb)
                p2 = (xb * cb - y * sb, xb * sb + y * cb)
                segs.append([p1, p2])
    return segs


def ellipse_pts(cx, cy, rx, ry, a0=0.0, a1=360.0, n=None):
    n = n or max(24, int(abs(a1 - a0) / 3))
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# ---------------------------------------------------------------- 立体投影与自动消隐
def oblique(x, y, z, k=0.5, ang=45):
    """斜二测：x 向右、y 向纵深（缩短一半、45°）、z 向上。"""
    a = math.radians(ang)
    return [x + k * y * math.cos(a), z + k * y * math.sin(a)]


def _rot_xyz(x, y, z, yaw_deg=0.0, pitch_deg=0.0):
    if yaw_deg:
        rz = math.radians(yaw_deg)
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
    if pitch_deg:
        rx = math.radians(pitch_deg)
        cx, sx = math.cos(rx), math.sin(rx)
        y, z = y * cx - z * sx, y * sx + z * cx
    return (x, y, z)


def _polyhedron_hlr(spec):
    """对任意凸多面体（顶点+面片）自动计算外法线并区分可见实线与遮挡虚线。"""
    raw_v = spec["vertices"]
    faces = spec["faces"]
    yaw = spec.get("yaw", 0.0)
    pitch = spec.get("pitch", 0.0)
    k = spec.get("k", 0.5)
    ang = spec.get("ang", 45.0)
    v3 = {name: _rot_xyz(c[0], c[1], c[2], yaw, pitch) for name, c in raw_v.items()}

    # 辅助分点（如棱的中点/三等分点）
    for m_name, pair in spec.get("midpoints", {}).items():
        p1, p2 = v3[pair[0]], v3[pair[1]]
        v3[m_name] = tuple((p1[i] + p2[i]) / 2.0 for i in range(3))
    for i_name, (u, v, t) in spec.get("interp", {}).items():
        p1, p2 = v3[u], v3[v]
        v3[i_name] = tuple(p1[j] + (p2[j] - p1[j]) * t for j in range(3))

    base_names = list(raw_v.keys())
    cx = sum(v3[n][0] for n in base_names) / len(base_names)
    cy = sum(v3[n][1] for n in base_names) / len(base_names)
    cz = sum(v3[n][2] for n in base_names) / len(base_names)

    a_rad = math.radians(ang)
    # 沿斜二测投影反方向看向物体表面的视线向量 (kx, -1, kz)
    view = (k * math.cos(a_rad), -1.0, k * math.sin(a_rad))

    edge_visible = {}
    for face in faces:
        fpts = [v3[n] for n in face]
        # Newell 法线
        nx = ny = nz = 0.0
        m = len(fpts)
        for i in range(m):
            p1, p2 = fpts[i], fpts[(i + 1) % m]
            nx += (p1[1] - p2[1]) * (p1[2] + p2[2])
            ny += (p1[2] - p2[2]) * (p1[0] + p2[0])
            nz += (p1[0] - p2[0]) * (p1[1] + p2[1])
        fcx = sum(p[0] for p in fpts) / m
        fcy = sum(p[1] for p in fpts) / m
        fcz = sum(p[2] for p in fpts) / m
        if nx * (fcx - cx) + ny * (fcy - cy) + nz * (fcz - cz) < 0:
            nx, ny, nz = -nx, -ny, -nz
        front = (nx * view[0] + ny * view[1] + nz * view[2]) > 1e-9
        for i in range(m):
            u, v = face[i], face[(i + 1) % m]
            key = (u, v) if u <= v else (v, u)
            edge_visible[key] = edge_visible.get(key, False) or front

    pts = {n: oblique(c[0], c[1], c[2], k, ang) for n, c in v3.items()}
    items = []
    for (u, v), vis in edge_visible.items():
        items.append({"type": "seg", "from": u, "to": v, **({} if vis else {"style": "dashed"})})
    for sec in spec.get("sections", []):
        items.append({"type": "poly", **sec})
    return pts, items


# ---------------------------------------------------------------- 预设图形
def preset(spec):
    p = spec.get("preset")
    if not p:
        return spec
    L = spec.get("labels")
    items, pts, auto_dirs = [], {}, {}
    if p == "polyhedron":
        pts, items = _polyhedron_hlr(spec)
    elif p in ("cube", "cuboid"):
        a = spec.get("a", 30); b = spec.get("b", a); c = spec.get("c", a)
        names = L or ["A", "B", "C", "D", "A_1", "B_1", "C_1", "D_1"]
        coords = [(0, 0, 0), (a, 0, 0), (a, b, 0), (0, b, 0), (0, 0, c), (a, 0, c), (a, b, c), (0, b, c)]
        for n, (x, y, z) in zip(names, coords):
            pts[n] = oblique(x, y, z)
        A, B, C, D, A1, B1, C1, D1 = names
        for u, v in [(A, B), (B, C), (A, A1), (B, B1), (C, C1), (A1, B1), (B1, C1), (C1, D1), (D1, A1)]:
            items.append({"type": "seg", "from": u, "to": v})
        for u, v in [(A, D), (D, C), (D, D1)]:
            items.append({"type": "seg", "from": u, "to": v, "style": "dashed"})
        auto_dirs = {
            A: [-0.8, -0.75], B: [0.55, -0.85], C: [1.0, -0.25], D: [-1.0, 0.55],
            A1: [-1.0, 0.15], B1: [0.95, -0.55], C1: [0.85, 0.65], D1: [-0.45, 0.95],
        }
    elif p == "pyramid":            # 正四棱锥 P-ABCD
        a = spec.get("a", 30); h = spec.get("h", 30)
        names = L or ["A", "B", "C", "D", "P"]
        A, B, C, D, P = names
        for n, (x, y, z) in zip(names, [(0, 0, 0), (a, 0, 0), (a, a, 0), (0, a, 0), (a / 2, a / 2, h)]):
            pts[n] = oblique(x, y, z)
        for u, v in [(A, B), (B, C), (P, A), (P, B), (P, C)]:
            items.append({"type": "seg", "from": u, "to": v})
        for u, v in [(A, D), (D, C), (P, D)]:
            items.append({"type": "seg", "from": u, "to": v, "style": "dashed"})
        auto_dirs = {A: [-0.85, -0.7], B: [0.6, -0.85], C: [1.0, -0.2], D: [-1.0, 0.35], P: [0.0, 1.0]}
        if spec.get("height"):
            O = spec.get("height_label", "O")
            pts[O] = oblique(a / 2, a / 2, 0)
            items += [
                {"type": "seg", "from": A, "to": C, "style": "dashed"},
                {"type": "seg", "from": B, "to": D, "style": "dashed"},
                {"type": "seg", "from": P, "to": O, "style": "dashed"},
                {"type": "dot", "at": O},
            ]
            auto_dirs[O] = [0.25, -1.0]
    elif p == "tetrahedron":        # 三棱锥 P-ABC
        a = spec.get("a", 32); h = spec.get("h", 28)
        names = L or ["A", "B", "C", "P"]
        A, B, C, P = names
        for n, (x, y, z) in zip(names, [(0, 0, 0), (a * 0.42, -a * 0.55, 0), (a, 0, 0), (a * 0.48, -a * 0.12, h)]):
            pts[n] = oblique(x, y, z)
        for u, v in [(A, B), (B, C), (P, A), (P, B), (P, C)]:
            items.append({"type": "seg", "from": u, "to": v})
        items.append({"type": "seg", "from": A, "to": C, "style": "dashed"})
        auto_dirs = {A: [-1.0, -0.2], B: [0.0, -1.0], C: [1.0, -0.2], P: [0.0, 1.0]}
    elif p == "prism3":             # 三棱柱 ABC-A_1B_1C_1
        a = spec.get("a", 30); h = spec.get("h", 28)
        names = L or ["A", "B", "C", "A_1", "B_1", "C_1"]
        A, B, C, A1, B1, C1 = names
        base_xyz = [(0, 0, 0), (a * 0.42, -a * 0.58, 0), (a, 0, 0)]
        for n, (x, y, z) in zip([A, B, C], base_xyz):
            pts[n] = oblique(x, y, z)
        for n, (x, y, z) in zip([A1, B1, C1], [(x, y, h) for x, y, _ in base_xyz]):
            pts[n] = oblique(x, y, z)
        for u, v in [(A, B), (B, C), (A, A1), (B, B1), (C, C1), (A1, B1), (B1, C1), (C1, A1)]:
            items.append({"type": "seg", "from": u, "to": v})
        items.append({"type": "seg", "from": A, "to": C, "style": "dashed"})
        auto_dirs = {
            A: [-1.0, -0.2], B: [0.0, -1.0], C: [1.0, -0.2],
            A1: [-1.0, 0.3], B1: [0.75, -0.65], C1: [1.0, 0.3],
        }
    elif p in ("cylinder", "cone"):
        r = spec.get("r", 14); h = spec.get("h", 32); ry = r * 0.35
        names = L or (["O", "O_1"] if p == "cylinder" else ["O", "P"])
        pts[names[0]] = [0, 0]
        items.append({"type": "ellipse", "center": names[0], "rx": r, "ry": ry, "half_dashed": True})
        items.append({"type": "dot", "at": names[0]})
        if p == "cylinder":
            pts[names[1]] = [0, h]
            items.append({"type": "ellipse", "center": names[1], "rx": r, "ry": ry})
            items.append({"type": "dot", "at": names[1]})
            items += [{"type": "seg", "from": [-r, 0], "to": [-r, h]}, {"type": "seg", "from": [r, 0], "to": [r, h]},
                      {"type": "seg", "from": names[0], "to": names[1], "style": "dashed"}]
            auto_dirs = {names[0]: [-0.9, -0.45], names[1]: [-0.9, 0.45]}
        else:
            pts[names[1]] = [0, h]
            items += [{"type": "seg", "from": [-r, 0], "to": names[1]}, {"type": "seg", "from": [r, 0], "to": names[1]},
                      {"type": "seg", "from": names[0], "to": names[1], "style": "dashed"}]
            auto_dirs = {names[0]: [-0.9, -0.45], names[1]: [0.0, 1.0]}
    elif p == "sphere":
        r = spec.get("r", 16)
        names = L or ["O"]
        pts[names[0]] = [0, 0]
        items += [{"type": "circle", "center": names[0], "r": r},
                  {"type": "ellipse", "center": names[0], "rx": r, "ry": r * 0.3, "half_dashed": True},
                  {"type": "dot", "at": names[0]}]
        auto_dirs = {names[0]: [-0.85, -0.55]}
    elif p == "ellipse_axes":
        a = spec.get("a", 22); b = spec.get("b", 14)
        if spec.get("axes", True):
            items.append({"type": "axes", "xmin": -a * 1.28, "xmax": a * 1.32, "ymin": -b * 1.35, "ymax": b * 1.38})
        items.append({"type": "ellipse", "center": [0, 0], "rx": a, "ry": b})
        if spec.get("foci", True) and a > b:
            c = math.sqrt(a * a - b * b)
            pts["F_1"] = [-c, 0]; pts["F_2"] = [c, 0]
            items += [{"type": "dot", "at": "F_1"}, {"type": "dot", "at": "F_2"}]
            auto_dirs["F_1"] = [0, -1]; auto_dirs["F_2"] = [0, -1]
    elif p == "hyperbola":
        a = spec.get("a", 9); b = spec.get("b", 7); xm = spec.get("xmax", 22)
        ym = b * math.sqrt(max(0.0, (xm / a) ** 2 - 1.0))
        if spec.get("axes", True):
            items.append({"type": "axes", "xmin": -xm * 1.15, "xmax": xm * 1.18, "ymin": -ym * 1.18, "ymax": ym * 1.22})
        tmax = math.acosh(max(1.0, xm / a))
        for sgn in (1, -1):
            branch = [(sgn * a * math.cosh(-tmax + 2 * tmax * i / 120),
                       b * math.sinh(-tmax + 2 * tmax * i / 120)) for i in range(121)]
            items.append({"type": "poly", "pts": branch, "closed": False})
        if spec.get("asymptotes", True):
            items += [
                {"type": "seg", "from": [-xm, -b / a * xm], "to": [xm, b / a * xm], "style": "dashed"},
                {"type": "seg", "from": [-xm, b / a * xm], "to": [xm, -b / a * xm], "style": "dashed"},
            ]
        if spec.get("foci", True):
            c = math.hypot(a, b)
            pts["F_1"] = [-c, 0]; pts["F_2"] = [c, 0]
            items += [{"type": "dot", "at": "F_1"}, {"type": "dot", "at": "F_2"}]
            auto_dirs["F_1"] = [0, -1]; auto_dirs["F_2"] = [0, -1]
    elif p == "parabola":
        pv = spec.get("p", 8); xm = spec.get("xmax", 20)
        ym = math.sqrt(2 * pv * xm)
        if spec.get("axes", True):
            items.append({"type": "axes", "xmin": -max(pv, 6), "xmax": xm * 1.18, "ymin": -ym * 1.18, "ymax": ym * 1.22})
        curve = [(y * y / (2 * pv), y) for y in (-ym + 2 * ym * i / 120 for i in range(121))]
        items.append({"type": "poly", "pts": curve, "closed": False})
        if spec.get("focus", True):
            pts["F"] = [pv / 2, 0]
            items.append({"type": "dot", "at": "F"})
            auto_dirs["F"] = [0.2, -1]
        if spec.get("directrix", True):
            items.append({"type": "seg", "from": [-pv / 2, -ym * 1.05], "to": [-pv / 2, ym * 1.05], "style": "dashed"})
            items.append({"type": "label", "at": [-pv / 2, ym * 1.05], "text": "l", "offset": [-2.2, 0]})
    else:
        raise ValueError(f"未知预设: {p}")
    spec = dict(spec)
    spec["points"] = {**pts, **spec.get("points", {})}
    spec["items"] = items + spec.get("items", [])
    if auto_dirs:
        spec["label_dirs"] = {**auto_dirs, **spec.get("label_dirs", {})}
    return spec


# ---------------------------------------------------------------- 数学标签排版树
def _read_braced(s, i):
    if i < len(s) and s[i] == "{":
        depth, j = 1, i + 1
        while j < len(s) and depth > 0:
            if s[j] == "{":
                depth += 1
            elif s[j] == "}":
                depth -= 1
            j += 1
        return s[i + 1:j - 1], j
    return s[i:i + 1], i + 1


_UPRIGHT_FUNCS = (
    "arcsin", "arccos", "arctan", "sin", "cos", "tan", "cot", "sec", "csc",
    "log", "ln", "lg", "lim", "max", "min", "Rt",
)


def _parse_tokens(text):
    """把标签字符串解析为结构化节点，支持 _ / ^ / ' / «a|b» / \\frac{a}{b} / √ / \\sqrt / \\vec。"""
    nodes, i = [], 0
    while i < len(text):
        fn_hit = next((fn for fn in _UPRIGHT_FUNCS if text.startswith(fn, i)), None)
        if fn_hit and (i == 0 or not text[i - 1].isalpha()):
            if nodes and nodes[-1][0] == "txt" and nodes[-1][2] == "rm":
                nodes[-1] = ("txt", nodes[-1][1] + fn_hit, "rm")
            else:
                nodes.append(("txt", fn_hit, "rm"))
            i += len(fn_hit)
            continue
        if text[i] == "«":
            end = text.index("»", i)
            num, den = text[i + 1:end].split("|", 1)
            nodes.append(("frac", _parse_tokens(num), _parse_tokens(den)))
            i = end + 1
        elif text.startswith("\\frac{", i):
            num, j = _read_braced(text, i + 5)
            den, j = _read_braced(text, j)
            nodes.append(("frac", _parse_tokens(num), _parse_tokens(den)))
            i = j
        elif text.startswith("\\sqrt", i):
            body, j = _read_braced(text, i + 5)
            nodes.append(("sqrt", _parse_tokens(body)))
            i = j
        elif text[i] == "√":
            body, j = _read_braced(text, i + 1)
            nodes.append(("sqrt", _parse_tokens(body)))
            i = j
        elif text.startswith("\\vec", i):
            body, j = _read_braced(text, i + 4)
            nodes.append(("vec", _parse_tokens(body)))
            i = j
        elif text[i] in ("_", "^"):
            kind = "sub" if text[i] == "_" else "sup"
            body, j = _read_braced(text, i + 1)
            sub = body if kind == "sub" else None
            sup = body if kind == "sup" else None
            if j < len(text) and text[j] in ("_", "^") and text[j] != text[i]:
                body2, j2 = _read_braced(text, j + 1)
                if text[j] == "_":
                    sub = body2
                else:
                    sup = body2
                j = j2
            nodes.append(("script", sub, sup))
            i = j
        elif text[i] == "'":
            j = i
            while j < len(text) and text[j] == "'":
                j += 1
            nodes.append(("script", None, "′" * (j - i)))
            i = j
        else:
            ch = text[i]
            kind = "cn" if "\u3400" <= ch <= "\u9fff" else (
                "it" if (ch.isalpha() and ch.isascii()) or ch in "αβγδεζηθικλμνξπρστυφχψω" else "rm"
            )
            if nodes and nodes[-1][0] == "txt" and nodes[-1][2] == kind:
                nodes[-1] = ("txt", nodes[-1][1] + ch, kind)
            else:
                nodes.append(("txt", ch, kind))
            i += 1
    return nodes


# ---------------------------------------------------------------- 渲染
class Fig:
    def __init__(self, spec):
        self.spec = preset(spec)
        self.points = {k: tuple(v) for k, v in self.spec.get("points", {}).items()}
        self.fills = []          # (pts_mm, colorref)
        self.hatches = []        # list of [p1, p2] mm
        self.paths = []          # (list of (x,y) mm, dashed)
        self.dots = []
        self.labels = []         # (text, x, y)
        self._build()

    def P(self, v):
        if isinstance(v, str):
            if v not in self.points:
                raise KeyError(f"未定义的点 {v}")
            return self.points[v]
        return tuple(v)

    def _apply_region(self, poly_pts, it):
        if it.get("fill"):
            self.fills.append((poly_pts, parse_colorref(it["fill"])))
        h = it.get("hatch")
        if h:
            ang = h.get("angle", 45.0) if isinstance(h, dict) else 45.0
            sp = h.get("spacing", 2.0) if isinstance(h, dict) else 2.0
            self.hatches.extend(hatch_polygon(poly_pts, ang, sp))

    def _build(self):
        auto_labels = self.spec.get("auto_labels", True)
        for it in self.spec["items"]:
            t = it["type"]
            dashed = it.get("style") == "dashed"
            if t == "seg":
                self.paths.append(([self.P(it["from"]), self.P(it["to"])], dashed))
            elif t == "poly":
                pts = [self.P(p) for p in it["pts"]]
                self._apply_region(pts, it)
                if it.get("closed", True):
                    pts = pts + [pts[0]]
                if not it.get("no_stroke", False):
                    self.paths.append((pts, dashed))
            elif t == "circle":
                c = self.P(it["center"])
                pts = ellipse_pts(c[0], c[1], it["r"], it["r"])
                self._apply_region(pts, it)
                if not it.get("no_stroke", False):
                    self.paths.append((pts, dashed))
            elif t == "ellipse":
                c = self.P(it["center"])
                full = ellipse_pts(c[0], c[1], it["rx"], it["ry"])
                self._apply_region(full, it)
                if not it.get("no_stroke", False):
                    if it.get("half_dashed"):
                        self.paths.append((ellipse_pts(c[0], c[1], it["rx"], it["ry"], 180, 360), False))
                        self.paths.append((ellipse_pts(c[0], c[1], it["rx"], it["ry"], 0, 180), True))
                    else:
                        self.paths.append((full, dashed))
            elif t == "area":
                sx = it.get("scale_x", 1.0); sy = it.get("scale_y", 1.0)
                env = {k: getattr(math, k) for k in dir(math) if not k.startswith("_")}
                n = it.get("samples", 120)
                upper, lower = [], []
                e2 = it.get("expr2", "0")
                for i in range(n + 1):
                    x = it["xmin"] + (it["xmax"] - it["xmin"]) * i / n
                    y1 = eval(it["expr"], {"__builtins__": {}}, {**env, "x": x})
                    y2 = eval(e2, {"__builtins__": {}}, {**env, "x": x})
                    upper.append((x * sx, y1 * sy))
                    lower.append((x * sx, y2 * sy))
                poly = upper + list(reversed(lower))
                self._apply_region(poly, it)
                if it.get("outline", False):
                    self.paths.append((poly + [poly[0]], dashed))
            elif t == "arc":
                c = self.P(it["center"])
                self.paths.append((ellipse_pts(c[0], c[1], it["r"], it["r"], it["start"], it["end"]), dashed))
            elif t == "right_angle":
                o, a, b = self.P(it["at"]), self.P(it["p1"]), self.P(it["p2"])
                s = it.get("size", 2.2)
                ua = self._unit(o, a); ub = self._unit(o, b)
                p1 = (o[0] + ua[0] * s, o[1] + ua[1] * s)
                p2 = (p1[0] + ub[0] * s, p1[1] + ub[1] * s)
                p3 = (o[0] + ub[0] * s, o[1] + ub[1] * s)
                self.paths.append(([p1, p2, p3], False))
            elif t == "angle":
                o, a, b = self.P(it["at"]), self.P(it["p1"]), self.P(it["p2"])
                r = it.get("r", 4)
                a0 = math.degrees(math.atan2(a[1] - o[1], a[0] - o[0]))
                a1 = math.degrees(math.atan2(b[1] - o[1], b[0] - o[0]))
                if (a1 - a0) % 360 > 180:
                    a0, a1 = a1, a0
                if a1 < a0:
                    a1 += 360
                self.paths.append((ellipse_pts(o[0], o[1], r, r, a0, a1), False))
                if it.get("text"):
                    mid = math.radians((a0 + a1) / 2)
                    self.labels.append((it["text"], o[0] + (r + 2.5) * math.cos(mid), o[1] + (r + 2.5) * math.sin(mid)))
            elif t == "dot":
                self.dots.append(self.P(it["at"]))
            elif t == "axes":
                x0, x1, y0, y1 = it["xmin"], it["xmax"], it["ymin"], it["ymax"]
                self.paths.append(([(x0, 0), (x1, 0)], False)); self._arrow((x1, 0), 0)
                self.paths.append(([(0, y0), (0, y1)], False)); self._arrow((0, y1), 90)
                self.labels.append((it.get("x_label", "x"), x1 - 0.5, -2.8))
                self.labels.append((it.get("y_label", "y"), 2.6, y1 - 0.5))
                self.labels.append((it.get("origin", "O"), -2.4, -2.6))
                for tick in it.get("xticks", []):
                    pos, lbl = (tick[0], tick[1]) if isinstance(tick, (list, tuple)) else (tick, str(tick).replace("-", "−"))
                    self.paths.append(([(pos, 0), (pos, 0.9)], False))
                    self.labels.append((lbl, pos, -3.2 if "«" in lbl or "\\frac" in lbl else -2.8))
                for tick in it.get("yticks", []):
                    pos, lbl = (tick[0], tick[1]) if isinstance(tick, (list, tuple)) else (tick, str(tick).replace("-", "−"))
                    self.paths.append(([(0, pos), (0.9, pos)], False))
                    self.labels.append((lbl, -3.2 if "«" in lbl or "\\frac" in lbl else -2.6, pos))
            elif t == "curve":
                sx = it.get("scale_x", 1.0); sy = it.get("scale_y", 1.0)
                env = {k: getattr(math, k) for k in dir(math) if not k.startswith("_")}
                pts, seg = [], []
                n = it.get("samples", 240)
                for i in range(n + 1):
                    x = it["xmin"] + (it["xmax"] - it["xmin"]) * i / n
                    try:
                        y = eval(it["expr"], {"__builtins__": {}}, {**env, "x": x})
                    except (ValueError, ZeroDivisionError):
                        y = None
                    lim = it.get("ylim")
                    if y is None or (lim and not (lim[0] <= y <= lim[1])):
                        if len(seg) > 1:
                            pts.append(seg)
                        seg = []
                        continue
                    seg.append((x * sx, y * sy))
                if len(seg) > 1:
                    pts.append(seg)
                for s in pts:
                    self.paths.append((s, dashed))
            elif t == "label":
                x, y = self.P(it["at"])
                d = it.get("offset")
                self.labels.append((it["text"], x + (d[0] if d else 0), y + (d[1] if d else 0)))
            elif t == "text":
                x, y = self.P(it["at"])
                self.labels.append((it["text"], x, y))
            else:
                raise ValueError(f"未知元素类型 {t}")
        if auto_labels:
            self._auto_point_labels()

    def _unit(self, o, p):
        d = math.hypot(p[0] - o[0], p[1] - o[1]) or 1
        return ((p[0] - o[0]) / d, (p[1] - o[1]) / d)

    def _arrow(self, tip, deg, size=2.4):
        a = math.radians(deg)
        for s in (150, -150):
            b = a + math.radians(s)
            self.paths.append(([tip, (tip[0] + size * math.cos(b), tip[1] + size * math.sin(b))], False))

    def _auto_point_labels(self):
        skip = set(self.spec.get("hide_labels", []))
        dirs = self.spec.get("label_dirs", {})
        if not self.points:
            return
        cx = sum(p[0] for p in self.points.values()) / len(self.points)
        cy = sum(p[1] for p in self.points.values()) / len(self.points)
        for name, (x, y) in self.points.items():
            if name in skip or name.startswith("_"):
                continue
            if name in dirs:
                ux, uy = dirs[name]
            else:
                ux, uy = x - cx, y - cy
                for pts, _ in self.paths:
                    for q in (pts[0], pts[-1]):
                        if q == (x, y):
                            other = pts[1] if q == pts[0] else pts[-2]
                            vx, vy = other[0] - x, other[1] - y
                            dl = math.hypot(vx, vy) or 1
                            ux -= vx / dl * 3; uy -= vy / dl * 3
            d = math.hypot(ux, uy) or 1
            self.labels.append((name, x + ux / d * LABEL_GAP_MM, y + uy / d * LABEL_GAP_MM))

    # ------------------------------------------------------------ 输出
    def bbox(self):
        xs, ys = [], []
        for pts, _ in self.paths:
            xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        for pts, _ in self.fills:
            xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        for text, x, y in self.labels:
            w_mm = max(2.5, len(text) * 1.1)
            h_mm = 3.8 if ("«" in text or "\\frac" in text) else 2.6
            xs += [x - w_mm, x + w_mm]; ys += [y - h_mm, y + h_mm]
        for x, y in self.dots:
            xs.append(x); ys.append(y)
        m = 1.5
        return min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m

    def write_emf(self, path):
        ref = user32.GetDC(None)
        ppm_x = gdi32.GetDeviceCaps(ref, 8) / gdi32.GetDeviceCaps(ref, 4)    # HORZRES / HORZSIZE
        ppm_y = gdi32.GetDeviceCaps(ref, 10) / gdi32.GetDeviceCaps(ref, 6)   # VERTRES / VERTSIZE
        x0, y0, x1, y1 = self.bbox()
        sc = 8.0   # 内部放大，提高精度
        def D(p):
            return POINT(int(round((p[0] - x0) * ppm_x * sc)), int(round((y1 - p[1]) * ppm_y * sc)))
        frame = RECT(0, 0, int((x1 - x0) * 100), int((y1 - y0) * 100))
        hdc = gdi32.CreateEnhMetaFileW(ref, path, ctypes.byref(frame), "EduEditor figure\0\0")
        user32.ReleaseDC(None, ref)
        gdi32.SetMapMode.argtypes = [HDC, ctypes.c_int]
        gdi32.SetMapMode(hdc, 8)
        gdi32.SetWindowExtEx.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        gdi32.SetViewportExtEx.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        gdi32.SetWindowExtEx(hdc, int(sc * 1000), int(sc * 1000), None)
        gdi32.SetViewportExtEx(hdc, 1000, 1000, None)

        # 1. 多边形实色填充
        if self.fills:
            gdi32.SelectObject(hdc, gdi32.GetStockObject(8))   # NULL_PEN
            for pts, colorref in self.fills:
                br = gdi32.CreateSolidBrush(colorref)
                old_br = gdi32.SelectObject(hdc, br)
                arr = (POINT * len(pts))(*[D(p) for p in pts])
                gdi32.Polygon(hdc, arr, len(pts))
                gdi32.SelectObject(hdc, old_br)
                gdi32.DeleteObject(br)

        # 2. 矢量斜线阴影
        if self.hatches:
            hpen = gdi32.CreatePen(0, max(1, int(round(HATCH_W_MM * ppm_x * sc))), 0x444444)
            old_hp = gdi32.SelectObject(hdc, hpen)
            for seg in self.hatches:
                arr = (POINT * 2)(D(seg[0]), D(seg[1]))
                gdi32.Polyline(hdc, arr, 2)
            gdi32.SelectObject(hdc, old_hp)
            gdi32.DeleteObject(hpen)

        # 3. 主线条（实线/虚线）与点
        pen = gdi32.CreatePen(0, max(1, int(round(LINE_W_MM * ppm_x * sc))), 0)
        old = gdi32.SelectObject(hdc, pen)
        gdi32.SelectObject(hdc, gdi32.GetStockObject(5))    # NULL_BRUSH
        for pts, dashed in self.paths:
            for part in (dash_polyline(pts) if dashed else [pts]):
                arr = (POINT * len(part))(*[D(p) for p in part])
                gdi32.Polyline(hdc, arr, len(part))
        gdi32.SelectObject(hdc, gdi32.GetStockObject(4))    # BLACK_BRUSH
        for p in self.dots:
            c = D(p); r = int(0.45 * ppm_x * sc)
            gdi32.Ellipse(hdc, c.x - r, c.y - r, c.x + r, c.y + r)
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteObject(pen)

        # 4. 富文本数学标注
        gdi32.SetBkMode(hdc, 1)
        gdi32.SetTextColor(hdc, 0)
        gdi32.SetTextAlign(hdc, 0)   # TA_LEFT|TA_TOP
        fh = int(FONT_MM * ppm_y * sc)
        def mkfont(h, italic, face):
            return gdi32.CreateFontW(-h, 0, 0, 0, 400, int(italic), 0, 0, 1, 0, 0, 5, 0, face)
        fonts = {
            (1.0, "it"): mkfont(fh, True, "Times New Roman"),
            (1.0, "rm"): mkfont(fh, False, "Times New Roman"),
            (1.0, "cn"): mkfont(fh, False, "宋体"),
            (FRAC_SCALE, "it"): mkfont(int(fh * FRAC_SCALE), True, "Times New Roman"),
            (FRAC_SCALE, "rm"): mkfont(int(fh * FRAC_SCALE), False, "Times New Roman"),
            (FRAC_SCALE, "cn"): mkfont(int(fh * FRAC_SCALE), False, "宋体"),
            (SUB_SCALE, "it"): mkfont(int(fh * SUB_SCALE), True, "Times New Roman"),
            (SUB_SCALE, "rm"): mkfont(int(fh * SUB_SCALE), False, "Times New Roman"),
            (SUB_SCALE, "cn"): mkfont(int(fh * SUB_SCALE), False, "宋体"),
        }
        thin_pen = gdi32.CreatePen(0, max(1, int(round(0.18 * ppm_x * sc))), 0)

        def text_w(s, scale, kind):
            key = (scale, kind) if (scale, kind) in fonts else (1.0, kind)
            gdi32.SelectObject(hdc, fonts[key])
            sz = SIZE()
            gdi32.GetTextExtentPoint32W(hdc, s, len(s), ctypes.byref(sz))
            return sz.cx

        def measure_nodes(nodes, scale=1.0):
            w = 0
            for nd in nodes:
                tag = nd[0]
                if tag == "txt":
                    w += text_w(nd[1], scale, nd[2])
                elif tag == "script":
                    sc_sub = SUB_SCALE if scale >= 0.99 else SUB_SCALE * FRAC_SCALE
                    w1 = sum(text_w(ch, sc_sub, "it" if ch.isalpha() and ch.isascii() else "rm") for ch in (nd[1] or ""))
                    w2 = sum(text_w(ch, sc_sub, "it" if ch.isalpha() and ch.isascii() else "rm") for ch in (nd[2] or ""))
                    w += max(w1, w2)
                elif tag == "frac":
                    w += max(measure_nodes(nd[1], FRAC_SCALE), measure_nodes(nd[2], FRAC_SCALE)) + int(fh * 0.25)
                elif tag == "sqrt":
                    w += text_w("√", scale, "rm") + measure_nodes(nd[1], scale) + int(fh * 0.12)
                elif tag == "vec":
                    w += measure_nodes(nd[1], scale)
            return w

        def draw_nodes(nodes, x, top, scale=1.0):
            cur_h = int(fh * scale)
            for nd in nodes:
                tag = nd[0]
                if tag == "txt":
                    key = (scale, nd[2]) if (scale, nd[2]) in fonts else (1.0, nd[2])
                    gdi32.SelectObject(hdc, fonts[key])
                    gdi32.TextOutW(hdc, x, top, nd[1], len(nd[1]))
                    x += text_w(nd[1], scale, nd[2])
                elif tag == "script":
                    sc_sub = SUB_SCALE if scale >= 0.99 else SUB_SCALE * FRAC_SCALE
                    w_max = 0
                    for idx, txt_s in ((0, nd[1]), (1, nd[2])):
                        if not txt_s:
                            continue
                        sx_cur = x
                        dy = int(cur_h * 0.50) if idx == 0 else -int(cur_h * 0.14)
                        for ch in txt_s:
                            knd = "it" if (ch.isalpha() and ch.isascii()) or ch in "αβγθπφ" else "rm"
                            f_sub = mkfont(int(fh * sc_sub), knd == "it", "Times New Roman")
                            old_f = gdi32.SelectObject(hdc, f_sub)
                            sz = SIZE(); gdi32.GetTextExtentPoint32W(hdc, ch, 1, ctypes.byref(sz))
                            gdi32.TextOutW(hdc, sx_cur, top + dy, ch, 1)
                            gdi32.SelectObject(hdc, old_f)
                            gdi32.DeleteObject(f_sub)
                            sx_cur += sz.cx
                        w_max = max(w_max, sx_cur - x)
                    x += w_max
                elif tag == "frac":
                    wn = measure_nodes(nd[1], FRAC_SCALE)
                    wd = measure_nodes(nd[2], FRAC_SCALE)
                    wf = max(wn, wd) + int(fh * 0.25)
                    bar_y = top + int(fh * 0.52)
                    fh_f = int(fh * FRAC_SCALE)
                    draw_nodes(nd[1], x + (wf - wn) // 2, bar_y - int(fh_f * 0.96), FRAC_SCALE)
                    draw_nodes(nd[2], x + (wf - wd) // 2, bar_y + int(fh_f * 0.08), FRAC_SCALE)
                    old_p = gdi32.SelectObject(hdc, thin_pen)
                    bar = (POINT * 2)(POINT(x + int(fh * 0.05), bar_y), POINT(x + wf - int(fh * 0.05), bar_y))
                    gdi32.Polyline(hdc, bar, 2)
                    gdi32.SelectObject(hdc, old_p)
                    x += wf
                elif tag == "sqrt":
                    wr = text_w("√", scale, "rm")
                    wb = measure_nodes(nd[1], scale)
                    gdi32.SelectObject(hdc, fonts[(scale, "rm")])
                    gdi32.TextOutW(hdc, x, top, "√", 1)
                    draw_nodes(nd[1], x + wr, top + int(cur_h * 0.06), scale)
                    old_p = gdi32.SelectObject(hdc, thin_pen)
                    y_bar = top + int(cur_h * 0.08)
                    bar = (POINT * 2)(POINT(x + wr - int(cur_h * 0.04), y_bar), POINT(x + wr + wb + int(cur_h * 0.08), y_bar))
                    gdi32.Polyline(hdc, bar, 2)
                    gdi32.SelectObject(hdc, old_p)
                    x += wr + wb + int(cur_h * 0.12)
                elif tag == "vec":
                    wb = measure_nodes(nd[1], scale)
                    draw_nodes(nd[1], x, top, scale)
                    old_p = gdi32.SelectObject(hdc, thin_pen)
                    y_arr = top - int(cur_h * 0.06)
                    x_end = x + wb
                    shaft = (POINT * 2)(POINT(x, y_arr), POINT(x_end, y_arr))
                    barb = (POINT * 3)(POINT(x_end - int(cur_h * 0.16), y_arr - int(cur_h * 0.10)),
                                       POINT(x_end, y_arr),
                                       POINT(x_end - int(cur_h * 0.16), y_arr + int(cur_h * 0.10)))
                    gdi32.Polyline(hdc, shaft, 2)
                    gdi32.Polyline(hdc, barb, 3)
                    gdi32.SelectObject(hdc, old_p)
                    x += wb

        for text, x, y in self.labels:
            nodes = _parse_tokens(text)
            total_w = measure_nodes(nodes, 1.0)
            c = D((x, y))
            draw_nodes(nodes, c.x - total_w // 2, c.y - int(fh * 0.55), 1.0)

        for f in fonts.values():
            gdi32.DeleteObject(f)
        gdi32.DeleteObject(thin_pen)
        return gdi32.CloseEnhMetaFile(hdc)


def to_clipboard(hemf):
    copy = gdi32.CopyEnhMetaFileW(hemf, None)
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("无法打开剪贴板")
    user32.EmptyClipboard()
    user32.SetClipboardData(14, copy)   # CF_ENHMETAFILE
    user32.CloseClipboard()


def _click_at(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.03)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.025)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.08)


def _apply_wrap(wrap_mode, main_hwnd):
    """在刚粘贴的活动图形容器上按 Space 打开「属性」，设置左绕型/右绕型图文混排。"""
    user32.keybd_event(0x20, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(0x20, 0, 2, 0)
    buf = ctypes.create_unicode_buffer(64)
    r = RECT()
    dlg = None
    for _ in range(30):
        time.sleep(0.04)
        fw = user32.GetForegroundWindow()
        if fw:
            user32.GetWindowTextW(fw, buf, 64)
            if buf.value == "属性":
                user32.GetWindowRect(fw, ctypes.byref(r))
                if (r.right - r.left) > 400 and r.left > 0:
                    dlg = fw
                    break
    if not dlg:
        raise RuntimeError("未弹出容器「属性」对话框或坐标未就绪")
    time.sleep(0.12)
    # 相对于「属性」对话框左上角的已校准偏移（573x801）：
    # 左文右图 (wrap=right): 左绕型 (347, 176) + 对齐方式右侧 (459, 415) + 确定 (339, 749)
    # 左图右文 (wrap=left):  右绕型 (462, 176) + 对齐方式左侧 (276, 415) + 确定 (339, 749)
    if wrap_mode == "right":
        _click_at(r.left + 347, r.top + 176)
        _click_at(r.left + 459, r.top + 415)
    else:
        _click_at(r.left + 462, r.top + 176)
        _click_at(r.left + 276, r.top + 415)
    _click_at(r.left + 339, r.top + 749)
    time.sleep(0.25)
    if user32.GetForegroundWindow() != main_hwnd:
        user32.SwitchToThisWindow(main_hwnd, True)
        time.sleep(0.15)


def paste_into_editer(title=None, wrap="inline"):
    found = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, _):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(h, buf, 256)
        if user32.IsWindowVisible(h) and buf.value.startswith("Editer - ["):
            found.append((h, buf.value))
        return True
    user32.EnumWindows(cb, 0)
    if not found:
        raise RuntimeError("没有找到 EduEditer 窗口")
    if title:
        found = [f for f in found if f[1] == title]
        if not found:
            raise RuntimeError(f"没有找到标题为 {title!r} 的窗口")
    h = found[0][0]
    user32.SwitchToThisWindow(h, True)
    time.sleep(0.3)
    if user32.GetForegroundWindow() != h:
        raise RuntimeError("EduEditer 没有切到前台")
    for vk, up in ((0x11, 0), (0x56, 0), (0x56, 2), (0x11, 2)):   # Ctrl+V
        user32.keybd_event(vk, 0, up, 0)
        time.sleep(0.03)
    time.sleep(0.55)
    w = user32.GetSystemMetrics(0)
    h_scr = user32.GetSystemMetrics(1)
    if wrap in ("right", "left"):
        _apply_wrap(wrap, h)
        # 环绕后容器仍在绘图模式：避开图形所在侧，单击正文另一侧空白退出容器，再 Ctrl+End 回到文末
        cx = int(w * (0.33 if wrap == "right" else 0.69))
        _click_at(cx, int(h_scr * 0.52))
    else:
        # 嵌入型：单击正文页右侧空白区一次（严禁双击以免触发缩放）退出活动图形容器
        _click_at(int(w * 0.69), int(h_scr * 0.52))
        time.sleep(0.20)
    for vk, up in ((0x11, 0), (0x23, 0), (0x23, 2), (0x11, 2)):   # Ctrl+End
        user32.keybd_event(vk, 0, up, 0)
        time.sleep(0.02)
    time.sleep(0.20)
    return found[0][1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--out", required=True)
    ap.add_argument("--paste", action="store_true")
    ap.add_argument("--wrap", choices=["inline", "right", "left"], default="inline")
    ap.add_argument("--title")
    a = ap.parse_args()
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    with open(a.spec, encoding="utf-8-sig") as f:
        spec = json.load(f)
    hemf = Fig(spec).write_emf(a.out)
    if not hemf:
        sys.exit("EMF 生成失败")
    print("EMF:", a.out)
    if a.paste:
        to_clipboard(hemf)
        print("已粘贴到:", paste_into_editer(a.title, a.wrap))
    gdi32.DeleteEnhMetaFile(hemf)


if __name__ == "__main__":
    main()
