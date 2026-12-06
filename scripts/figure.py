"""EduEditor 几何/函数图生成器：JSON 描述 -> 增强型图元文件 (EMF)，可选直接粘贴进 EduEditor。

用法：
  python figure.py spec.json --out fig.emf [--paste] [--wrap inline|right|left] [--width-mm 48] [--strict] [--title "Editer - [新建文档1]"]

坐标单位为毫米，y 轴向上。所有线条（含虚线、曲线、椭圆、剖面阴影线）都按折线/线段手工生成，
保证任何程序打开 EMF 都显示一致。支持物理宽度归一化、多边形填充与斜线阴影、扇形/空心点/向量箭头、
圆锥曲线预设、分式/根号/向量标注、24方向多半径标注防碰撞避让、阴影区自动留白遮罩，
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
LABEL_GAP_MM = 2.6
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


# ---------------------------------------------------------------- 几何与碰撞工具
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


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1):
            inside = not inside
    return inside


def _point_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _seg_seg_intersect(a1, a2, b1, b2):
    def ccw(p1, p2, p3):
        return (p3[1] - p1[1]) * (p2[0] - p1[0]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
    if max(a1[0], a2[0]) < min(b1[0], b2[0]) or max(b1[0], b2[0]) < min(a1[0], a2[0]):
        return False
    if max(a1[1], a2[1]) < min(b1[1], b2[1]) or max(b1[1], b2[1]) < min(a1[1], a2[1]):
        return False
    d1 = ccw(a1, a2, b1); d2 = ccw(a1, a2, b2)
    d3 = ccw(b1, b2, a1); d4 = ccw(b1, b2, a2)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    return (_point_seg_dist(b1[0], b1[1], a1[0], a1[1], a2[0], a2[1]) < 1e-9 or
            _point_seg_dist(b2[0], b2[1], a1[0], a1[1], a2[0], a2[1]) < 1e-9 or
            _point_seg_dist(a1[0], a1[1], b1[0], b1[1], b2[0], b2[1]) < 1e-9 or
            _point_seg_dist(a2[0], a2[1], b1[0], b1[1], b2[0], b2[1]) < 1e-9)


def seg_rect_dist(p1, p2, rect):
    """计算线段 (p1, p2) 到轴对齐矩形 (x0, y0, x1, y1) 的精确欧氏距离（相交或包含返回 0.0）。"""
    x0, y0, x1, y1 = rect
    if max(p1[0], p2[0]) >= x0 and min(p1[0], p2[0]) <= x1 and max(p1[1], p2[1]) >= y0 and min(p1[1], p2[1]) <= y1:
        if (x0 <= p1[0] <= x1 and y0 <= p1[1] <= y1) or (x0 <= p2[0] <= x1 and y0 <= p2[1] <= y1):
            return 0.0
        edges = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
        for e1, e2 in edges:
            if _seg_seg_intersect(p1, p2, e1, e2):
                return 0.0
    d = min(
        _point_seg_dist(x0, y0, p1[0], p1[1], p2[0], p2[1]),
        _point_seg_dist(x1, y0, p1[0], p1[1], p2[0], p2[1]),
        _point_seg_dist(x1, y1, p1[0], p1[1], p2[0], p2[1]),
        _point_seg_dist(x0, y1, p1[0], p1[1], p2[0], p2[1]),
    )
    for px, py in (p1, p2):
        cx = max(x0, min(px, x1))
        cy = max(y0, min(py, y1))
        d = min(d, math.hypot(px - cx, py - cy))
    return d


def rects_overlap(r1, r2):
    return not (r1[2] <= r2[0] or r2[2] <= r1[0] or r1[3] <= r2[1] or r2[3] <= r1[1])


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
    view = (k * math.cos(a_rad), -1.0, k * math.sin(a_rad))

    edge_visible = {}
    for face in faces:
        fpts = [v3[n] for n in face]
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


def estimate_nodes_mm(nodes, scale=1.0):
    """估算数学标注的物理包围盒宽高 (w_mm, h_mm)，用于无碰撞自动避让。"""
    w = 0.0
    h = FONT_MM * scale
    for nd in nodes:
        tag = nd[0]
        if tag == "txt":
            for ch in nd[1]:
                w += FONT_MM * scale * (0.98 if "\u3400" <= ch <= "\u9fff" else 0.56)
        elif tag == "script":
            sc = SUB_SCALE if scale >= 0.99 else SUB_SCALE * FRAC_SCALE
            w1 = len(nd[1] or "") * FONT_MM * sc * 0.55
            w2 = len(nd[2] or "") * FONT_MM * sc * 0.55
            w += max(w1, w2)
            if nd[1]:
                h = max(h, FONT_MM * scale * 1.15)
            if nd[2]:
                h = max(h, FONT_MM * scale * 1.15)
        elif tag == "frac":
            wn, _ = estimate_nodes_mm(nd[1], FRAC_SCALE)
            wd, _ = estimate_nodes_mm(nd[2], FRAC_SCALE)
            w += max(wn, wd) + 0.9
            h = max(h, FONT_MM * 1.85)
        elif tag == "sqrt":
            wb, hb = estimate_nodes_mm(nd[1], scale)
            w += wb + FONT_MM * scale * 0.55
            h = max(h, hb * 1.12)
        elif tag == "vec":
            wb, hb = estimate_nodes_mm(nd[1], scale)
            w += wb
            h = max(h, hb * 1.15)
    return max(w, 1.8), h


# ---------------------------------------------------------------- 渲染
class Fig:
    def __init__(self, spec, width_mm=None):
        self.spec = preset(spec)
        self.points = {k: tuple(v) for k, v in self.spec.get("points", {}).items()}
        self.fills = []          # (pts_mm, colorref)
        self.hatches = []        # list of [p1, p2] mm
        self.paths = []          # (list of (x,y) mm, dashed)
        self.arrowheads = []     # list of [tip, p1, p2] mm (filled triangles)
        self.dots = []
        self.open_dots = []      # ((x,y), r_mm)
        self._pending_labels = []  # (text, anchor_xy, pref_offset_xy, allow_move, halo_opt)
        self.labels = []         # (text, x, y, w_mm, h_mm, halo_opt)
        self._placed_rects = []  # [(x0, y0, x1, y1)]
        self._gscale = 1.0
        target_w = width_mm if width_mm is not None else self.spec.get("width_mm")
        if target_w:
            self._compute_gscale(float(target_w))
        self._build()

    def _compute_gscale(self, target_w):
        """在保持字号/线宽恒定前，先估算纯几何横向跨度并计算等比缩放系数。"""
        xs = [p[0] for p in self.points.values()]
        for it in self.spec["items"]:
            t = it["type"]
            if t == "seg":
                for k in ("from", "to"):
                    if isinstance(it[k], (list, tuple)):
                        xs.append(it[k][0])
            elif t == "poly":
                for p in it["pts"]:
                    if isinstance(p, (list, tuple)):
                        xs.append(p[0])
            elif t in ("circle", "arc", "sector"):
                c = self.points[it["center"]] if isinstance(it["center"], str) else it["center"]
                xs += [c[0] - it["r"], c[0] + it["r"]]
            elif t == "ellipse":
                c = self.points[it["center"]] if isinstance(it["center"], str) else it["center"]
                xs += [c[0] - it["rx"], c[0] + it["rx"]]
            elif t == "axes":
                xs += [it["xmin"], it["xmax"]]
            elif t in ("curve", "area"):
                sx = it.get("scale_x", 1.0)
                xs += [it["xmin"] * sx, it["xmax"] * sx]
        if len(xs) >= 2:
            raw_w = max(xs) - min(xs)
            if raw_w > 1e-6:
                self._gscale = target_w / raw_w

    def P(self, v):
        if isinstance(v, str):
            if v not in self.points:
                raise KeyError(f"未定义的点 {v}")
            p = self.points[v]
        else:
            p = tuple(v)
        return (p[0] * self._gscale, p[1] * self._gscale)

    def _apply_region(self, poly_pts, it):
        if it.get("fill"):
            self.fills.append((poly_pts, parse_colorref(it["fill"])))
        h = it.get("hatch")
        if h:
            ang = h.get("angle", 45.0) if isinstance(h, dict) else 45.0
            sp = h.get("spacing", 2.0) if isinstance(h, dict) else 2.0
            self.hatches.extend(hatch_polygon(poly_pts, ang, sp))

    def _add_arrowhead(self, tip, deg, size=2.3, style="filled"):
        a = math.radians(deg)
        if style == "open":
            for s in (152, -152):
                b = a + math.radians(s)
                self.paths.append(([tip, (tip[0] + size * math.cos(b), tip[1] + size * math.sin(b))], False))
        else:
            b1 = a + math.radians(160)
            b2 = a - math.radians(160)
            p1 = (tip[0] + size * math.cos(b1), tip[1] + size * math.sin(b1))
            p2 = (tip[0] + size * math.cos(b2), tip[1] + size * math.sin(b2))
            self.arrowheads.append([tip, p1, p2])

    def _build(self):
        sc = self._gscale
        auto_labels = self.spec.get("auto_labels", True)
        for it in self.spec["items"]:
            t = it["type"]
            dashed = it.get("style") == "dashed"
            if t == "seg":
                p1, p2 = self.P(it["from"]), self.P(it["to"])
                self.paths.append(([p1, p2], dashed))
                arr = it.get("arrow")
                if arr:
                    ast = it.get("arrow_style", "filled")
                    ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
                    if arr in ("end", "both"):
                        self._add_arrowhead(p2, ang, style=ast)
                    if arr in ("start", "both"):
                        self._add_arrowhead(p1, ang + 180.0, style=ast)
            elif t == "poly":
                pts = [self.P(p) for p in it["pts"]]
                self._apply_region(pts, it)
                if it.get("closed", True):
                    pts = pts + [pts[0]]
                if not it.get("no_stroke", False):
                    self.paths.append((pts, dashed))
            elif t == "circle":
                c = self.P(it["center"]); r = it["r"] * sc
                pts = ellipse_pts(c[0], c[1], r, r)
                self._apply_region(pts, it)
                if not it.get("no_stroke", False):
                    self.paths.append((pts, dashed))
            elif t == "ellipse":
                c = self.P(it["center"]); rx = it["rx"] * sc; ry = it["ry"] * sc
                full = ellipse_pts(c[0], c[1], rx, ry)
                self._apply_region(full, it)
                if not it.get("no_stroke", False):
                    if it.get("half_dashed"):
                        self.paths.append((ellipse_pts(c[0], c[1], rx, ry, 180, 360), False))
                        self.paths.append((ellipse_pts(c[0], c[1], rx, ry, 0, 180), True))
                    else:
                        self.paths.append((full, dashed))
            elif t == "sector":
                c = self.P(it["center"]); r = it["r"] * sc
                arc = ellipse_pts(c[0], c[1], r, r, it["start"], it["end"])
                poly = arc if it.get("mode") == "segment" else [c] + arc
                self._apply_region(poly, it)
                if not it.get("no_stroke", False):
                    self.paths.append((poly + [poly[0]], dashed))
            elif t == "area":
                sx = it.get("scale_x", 1.0) * sc; sy = it.get("scale_y", 1.0) * sc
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
                c = self.P(it["center"]); r = it["r"] * sc
                self.paths.append((ellipse_pts(c[0], c[1], r, r, it["start"], it["end"]), dashed))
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
                    self._pending_labels.append((
                        it["text"], o, ((r + 2.5) * math.cos(mid), (r + 2.5) * math.sin(mid)),
                        it.get("avoid", True), it.get("halo")
                    ))
            elif t == "dot":
                self.dots.append(self.P(it["at"]))
            elif t == "open_dot":
                self.open_dots.append((self.P(it["at"]), it.get("r", 0.62)))
            elif t == "axes":
                x0, x1, y0, y1 = it["xmin"] * sc, it["xmax"] * sc, it["ymin"] * sc, it["ymax"] * sc
                self.paths.append(([(x0, 0), (x1, 0)], False)); self._add_arrowhead((x1, 0), 0, style="open")
                self.paths.append(([(0, y0), (0, y1)], False)); self._add_arrowhead((0, y1), 90, style="open")
                self._pending_labels.append((it.get("x_label", "x"), (x1, 0), (-0.8, -2.8), True, None))
                self._pending_labels.append((it.get("y_label", "y"), (0, y1), (2.6, -0.8), True, None))
                if not ("origin" not in it and "O" in self.points):
                    self._pending_labels.append((it.get("origin", "O"), (0, 0), (-2.4, -2.6), True, None))
                for tick in it.get("xticks", []):
                    pos_raw, lbl = (tick[0], tick[1]) if isinstance(tick, (list, tuple)) else (tick, str(tick).replace("-", "−"))
                    pos = pos_raw * sc
                    self.paths.append(([(pos, 0), (pos, 0.9)], False))
                    dy = -3.4 if ("«" in lbl or "\\frac" in lbl) else -2.8
                    self._pending_labels.append((lbl, (pos, 0), (0.0, dy), True, None))
                for tick in it.get("yticks", []):
                    pos_raw, lbl = (tick[0], tick[1]) if isinstance(tick, (list, tuple)) else (tick, str(tick).replace("-", "−"))
                    pos = pos_raw * sc
                    self.paths.append(([(0, pos), (0.9, pos)], False))
                    dx = -3.4 if ("«" in lbl or "\\frac" in lbl) else -2.6
                    self._pending_labels.append((lbl, (0, pos), (dx, 0.0), True, None))
            elif t == "curve":
                sx = it.get("scale_x", 1.0) * sc; sy = it.get("scale_y", 1.0) * sc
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
                ax, ay = self.P(it["at"])
                d = it.get("offset")
                dx, dy = (d[0] * sc, d[1] * sc) if d else (0.0, 0.0)
                self._pending_labels.append((it["text"], (ax, ay), (dx, dy), it.get("avoid", True), it.get("halo")))
            elif t == "text":
                ax, ay = self.P(it["at"])
                self._pending_labels.append((it["text"], (ax, ay), (0.0, 0.0), it.get("avoid", False), it.get("halo")))
            else:
                raise ValueError(f"未知元素类型 {t}")

        if auto_labels:
            self._queue_auto_point_labels()
        self._resolve_all_labels()

    def _unit(self, o, p):
        d = math.hypot(p[0] - o[0], p[1] - o[1]) or 1
        return ((p[0] - o[0]) / d, (p[1] - o[1]) / d)

    def _queue_auto_point_labels(self):
        skip = set(self.spec.get("hide_labels", []))
        dirs = self.spec.get("label_dirs", {})
        if not self.points:
            return
        scaled_pts = {n: self.P(n) for n in self.points}
        cx = sum(p[0] for p in scaled_pts.values()) / len(scaled_pts)
        cy = sum(p[1] for p in scaled_pts.values()) / len(scaled_pts)
        strict_dirs = bool(self.spec.get("strict_label_dirs", False))
        for name, (x, y) in scaled_pts.items():
            if name in skip or name.startswith("_"):
                continue
            if name in dirs:
                ux, uy = dirs[name]
            else:
                ux, uy = x - cx, y - cy
                for pts, _ in self.paths:
                    for q in (pts[0], pts[-1]):
                        if abs(q[0] - x) < 1e-6 and abs(q[1] - y) < 1e-6:
                            other = pts[1] if q == pts[0] else pts[-2]
                            vx, vy = other[0] - x, other[1] - y
                            dl = math.hypot(vx, vy) or 1
                            ux -= vx / dl * 3; uy -= vy / dl * 3
            d = math.hypot(ux, uy) or 1
            w_mm, _ = estimate_nodes_mm(_parse_tokens(name))
            gap = LABEL_GAP_MM + 0.30 * max(0.0, w_mm - 2.2)
            self._pending_labels.append((name, (x, y), (ux / d * gap, uy / d * gap), not strict_dirs, None))

    def _obstacle_segs(self):
        segs = []
        for pts, _ in self.paths:
            for p1, p2 in zip(pts, pts[1:]):
                segs.append((p1, p2))
        for tri in self.arrowheads:
            segs += [(tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])]
        return segs

    def _solve_label_pos(self, anchor, pref_off, w_mm, h_mm, allow_move, obs_segs, obs_boxes):
        ax, ay = anchor
        px, py = ax + pref_off[0], ay + pref_off[1]
        pad = 0.28

        def rect_at(cx, cy):
            return (cx - w_mm / 2 - pad, cy - h_mm / 2 - pad, cx + w_mm / 2 + pad, cy + h_mm / 2 + pad)

        def eval_pos(cx, cy):
            r = rect_at(cx, cy)
            hits = 0
            min_d = 999.0
            for s1, s2 in obs_segs:
                d = seg_rect_dist(s1, s2, r)
                if d <= 1e-6:
                    hits += 1
                elif d < min_d:
                    min_d = d
            rect_hits = sum(1 for pr in self._placed_rects if rects_overlap(r, pr))
            box_hits = sum(1 for bx in obs_boxes if rects_overlap(r, bx))
            return r, hits, rect_hits + box_hits, (0.0 if hits else min_d)

        r0, h0, rh0, md0 = eval_pos(px, py)
        if not allow_move or (h0 == 0 and rh0 == 0 and md0 >= 0.35):
            return px, py, r0

        base_r = max(math.hypot(pref_off[0], pref_off[1]), 0.5 * math.hypot(w_mm, h_mm) + 1.1)
        pref_ang = math.atan2(pref_off[1], pref_off[0]) if (pref_off[0] or pref_off[1]) else 0.0
        best = None
        radii = ([0.0] if (pref_off[0] == 0 and pref_off[1] == 0) else []) + [
            base_r, base_r + 1.1, base_r + 2.3, base_r + 3.6
        ]
        for rad in radii:
            angs = [0.0] if rad == 0.0 else [pref_ang + math.radians(k * 15) for k in range(24)]
            for ang in angs:
                cx = ax + rad * math.cos(ang)
                cy = ay + rad * math.sin(ang)
                r, hits, rh, md = eval_pos(cx, cy)
                dist_pref = math.hypot(cx - px, cy - py)
                score = -10000.0 * hits - 15000.0 * rh + min(md, 2.0) * 25.0 - 2.8 * dist_pref
                if best is None or score > best[0]:
                    best = (score, cx, cy, r)
        return best[1], best[2], best[3]

    def _resolve_all_labels(self):
        obs_segs = self._obstacle_segs()
        obs_boxes = [(p[0] - 0.75, p[1] - 0.75, p[0] + 0.75, p[1] + 0.75) for p in self.dots]
        obs_boxes += [(p[0] - r - 0.3, p[1] - r - 0.3, p[0] + r + 0.3, p[1] + r + 0.3) for p, r in self.open_dots]
        for text, anchor, pref_off, allow_move, halo_opt in self._pending_labels:
            nodes = _parse_tokens(text)
            w_mm, h_mm = estimate_nodes_mm(nodes, 1.0)
            cx, cy, r = self._solve_label_pos(anchor, pref_off, w_mm, h_mm, allow_move, obs_segs, obs_boxes)
            self._placed_rects.append(r)
            self.labels.append((text, cx, cy, w_mm, h_mm, halo_opt))

    def check_overlaps(self):
        """检查最终所有标注是否仍与线段或其它标注碰撞，返回告警字符串列表。"""
        obs_segs = self._obstacle_segs()
        warns = []
        for idx, (text, cx, cy, w_mm, h_mm, _) in enumerate(self.labels):
            r = (cx - w_mm / 2 - 0.10, cy - h_mm / 2 - 0.10, cx + w_mm / 2 + 0.10, cy + h_mm / 2 + 0.10)
            for s1, s2 in obs_segs:
                if seg_rect_dist(s1, s2, r) <= 1e-6:
                    warns.append(f"标注 '{text}' @ ({cx:.1f},{cy:.1f}) 与线条重合")
                    break
            for j in range(idx + 1, len(self.labels)):
                t2, x2, y2, w2, h2, _ = self.labels[j]
                r2 = (x2 - w2 / 2 - 0.10, y2 - h2 / 2 - 0.10, x2 + w2 / 2 + 0.10, y2 + h2 / 2 + 0.10)
                if rects_overlap(r, r2):
                    warns.append(f"标注 '{text}' 与 '{t2}' 互叠")
        return warns

    # ------------------------------------------------------------ 输出
    def bbox(self):
        xs, ys = [], []
        for pts, _ in self.paths:
            xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        for pts, _ in self.fills:
            xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        for tri in self.arrowheads:
            xs += [p[0] for p in tri]; ys += [p[1] for p in tri]
        for _, x, y, w_mm, h_mm, _ in self.labels:
            xs += [x - w_mm / 2 - 0.6, x + w_mm / 2 + 0.6]
            ys += [y - h_mm / 2 - 0.6, y + h_mm / 2 + 0.6]
        for x, y in self.dots:
            xs.append(x); ys.append(y)
        for (x, y), r in self.open_dots:
            xs += [x - r, x + r]; ys += [y - r, y + r]
        m = 1.5
        return min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m

    def write_emf(self, path):
        ref = user32.GetDC(None)
        ppm_x = gdi32.GetDeviceCaps(ref, 8) / gdi32.GetDeviceCaps(ref, 4)
        ppm_y = gdi32.GetDeviceCaps(ref, 10) / gdi32.GetDeviceCaps(ref, 6)
        x0, y0, x1, y1 = self.bbox()
        sc = 8.0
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

        # 2.5 阴影区内标注留白遮罩（halo，在主线条之前绘制以免遮断实线/虚线）
        if self.hatches or any(lbl[5] for lbl in self.labels):
            gdi32.SelectObject(hdc, gdi32.GetStockObject(8))   # NULL_PEN
            for _, cx, cy, w_mm, h_mm, halo_opt in self.labels:
                if halo_opt is False:
                    continue
                r = (cx - w_mm / 2 - 0.2, cy - h_mm / 2 - 0.2, cx + w_mm / 2 + 0.2, cy + h_mm / 2 + 0.2)
                need_halo = bool(halo_opt) or any(seg_rect_dist(s[0], s[1], r) <= 1e-6 for s in self.hatches)
                if not need_halo:
                    continue
                bg_col = 0xFFFFFF
                for fpts, fcol in self.fills:
                    if point_in_poly(cx, cy, fpts):
                        bg_col = fcol
                br = gdi32.CreateSolidBrush(bg_col)
                old_br = gdi32.SelectObject(hdc, br)
                tl = D((cx - w_mm / 2 - 0.35, cy + h_mm / 2 + 0.25))
                br_pt = D((cx + w_mm / 2 + 0.35, cy - h_mm / 2 - 0.25))
                rect_pts = (POINT * 4)(tl, POINT(br_pt.x, tl.y), br_pt, POINT(tl.x, br_pt.y))
                gdi32.Polygon(hdc, rect_pts, 4)
                gdi32.SelectObject(hdc, old_br)
                gdi32.DeleteObject(br)

        # 3. 主线条（实线/虚线）、实心箭头、实心点与空心点
        pen = gdi32.CreatePen(0, max(1, int(round(LINE_W_MM * ppm_x * sc))), 0)
        old = gdi32.SelectObject(hdc, pen)
        gdi32.SelectObject(hdc, gdi32.GetStockObject(5))    # NULL_BRUSH
        for pts, dashed in self.paths:
            for part in (dash_polyline(pts) if dashed else [pts]):
                arr = (POINT * len(part))(*[D(p) for p in part])
                gdi32.Polyline(hdc, arr, len(part))
        gdi32.SelectObject(hdc, gdi32.GetStockObject(4))    # BLACK_BRUSH
        for tri in self.arrowheads:
            arr = (POINT * 3)(*[D(p) for p in tri])
            gdi32.Polygon(hdc, arr, 3)
        for p in self.dots:
            c = D(p); r = int(0.45 * ppm_x * sc)
            gdi32.Ellipse(hdc, c.x - r, c.y - r, c.x + r, c.y + r)
        if self.open_dots:
            wbr = gdi32.CreateSolidBrush(0xFFFFFF)
            old_wb = gdi32.SelectObject(hdc, wbr)
            for p, r_mm in self.open_dots:
                c = D(p); r_px = max(2, int(round(r_mm * ppm_x * sc)))
                gdi32.Ellipse(hdc, c.x - r_px, c.y - r_px, c.x + r_px, c.y + r_px)
            gdi32.SelectObject(hdc, old_wb)
            gdi32.DeleteObject(wbr)
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteObject(pen)

        # 4. 富文本数学标注
        gdi32.SetBkMode(hdc, 1)
        gdi32.SetTextColor(hdc, 0)
        gdi32.SetTextAlign(hdc, 0)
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

        for text, x, y, _, _, _ in self.labels:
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
    user32.SetClipboardData(14, copy)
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
        cx = int(w * (0.33 if wrap == "right" else 0.69))
        _click_at(cx, int(h_scr * 0.52))
    else:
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
    ap.add_argument("--width-mm", type=float, default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--title")
    a = ap.parse_args()
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    with open(a.spec, encoding="utf-8-sig") as f:
        spec = json.load(f)
    w_mm = a.width_mm
    if w_mm is None and spec.get("width_mm") is None and a.wrap in ("right", "left"):
        # 右绕/左绕图默认限制最大宽度为 48mm，避免挤压正文
        probe = Fig(spec)
        raw_w = probe.bbox()[2] - probe.bbox()[0]
        if raw_w > 50.0:
            w_mm = 48.0
    fig = Fig(spec, width_mm=w_mm)
    warns = fig.check_overlaps()
    for w in warns:
        print(f"WARN [overlap]: {w}", file=sys.stderr)
    if a.strict and warns:
        sys.exit(2)
    hemf = fig.write_emf(a.out)
    if not hemf:
        sys.exit("EMF 生成失败")
    print("EMF:", a.out)
    if a.paste:
        to_clipboard(hemf)
        print("已粘贴到:", paste_into_editer(a.title, a.wrap))
    gdi32.DeleteEnhMetaFile(hemf)


if __name__ == "__main__":
    main()
