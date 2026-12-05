"""EduEditor 几何/函数图生成器：JSON 描述 -> 增强型图元文件 (EMF)，可选直接粘贴进 EduEditor。

用法：
  python figure.py spec.json --out fig.emf [--png preview.png] [--paste] [--title "Editer - [新建文档1]"]

坐标单位为毫米，y 轴向上。所有线条（含虚线、曲线、椭圆）都按折线手工生成，
保证任何程序打开 EMF 都显示一致。顶点字母用 Times New Roman 斜体，下标数字正体。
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
_sig(gdi32.GetDeviceCaps, ctypes.c_int, HDC, ctypes.c_int)
_sig(gdi32.CreateEnhMetaFileW, HDC, HDC, wt.LPCWSTR, ctypes.POINTER(RECT), wt.LPCWSTR)
_sig(gdi32.CloseEnhMetaFile, HANDLE, HDC)
_sig(gdi32.DeleteEnhMetaFile, wt.BOOL, HANDLE)
_sig(gdi32.CopyEnhMetaFileW, HANDLE, HANDLE, wt.LPCWSTR)
_sig(gdi32.CreatePen, HGDIOBJ, ctypes.c_int, ctypes.c_int, wt.DWORD)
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
DASH_MM, GAP_MM = 1.6, 1.1
FONT_MM = 3.6          # 约五号字
SUB_SCALE = 0.62
LABEL_GAP_MM = 2.4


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


def ellipse_pts(cx, cy, rx, ry, a0=0.0, a1=360.0, n=None):
    n = n or max(24, int(abs(a1 - a0) / 3))
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# ---------------------------------------------------------------- 预设图形
def oblique(x, y, z, k=0.5, ang=45):
    """斜二测：x 向右、y 向纵深（缩短一半、45°）、z 向上。"""
    a = math.radians(ang)
    return [x + k * y * math.cos(a), z + k * y * math.sin(a)]


def preset(spec):
    p = spec.get("preset")
    if not p:
        return spec
    L = spec.get("labels")
    items, pts, auto_dirs = [], {}, {}
    if p in ("cube", "cuboid"):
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
    else:
        raise ValueError(f"未知预设: {p}")
    spec = dict(spec)
    spec["points"] = {**pts, **spec.get("points", {})}
    spec["items"] = items + spec.get("items", [])
    if auto_dirs:
        spec["label_dirs"] = {**auto_dirs, **spec.get("label_dirs", {})}
    return spec


# ---------------------------------------------------------------- 渲染
class Fig:
    def __init__(self, spec):
        self.spec = preset(spec)
        self.points = {k: tuple(v) for k, v in self.spec.get("points", {}).items()}
        self.paths = []          # (list of (x,y) mm, dashed)
        self.dots = []
        self.labels = []         # (text, x, y, align)  x,y = 中心点
        self._build()

    def P(self, v):
        if isinstance(v, str):
            if v not in self.points:
                raise KeyError(f"未定义的点 {v}")
            return self.points[v]
        return tuple(v)

    def _build(self):
        auto_labels = self.spec.get("auto_labels", True)
        for it in self.spec["items"]:
            t = it["type"]
            dashed = it.get("style") == "dashed"
            if t == "seg":
                self.paths.append(([self.P(it["from"]), self.P(it["to"])], dashed))
            elif t == "poly":
                pts = [self.P(p) for p in it["pts"]]
                if it.get("closed", True):
                    pts.append(pts[0])
                self.paths.append((pts, dashed))
            elif t == "circle":
                c = self.P(it["center"])
                self.paths.append((ellipse_pts(c[0], c[1], it["r"], it["r"]), dashed))
            elif t == "ellipse":
                c = self.P(it["center"])
                if it.get("half_dashed"):
                    self.paths.append((ellipse_pts(c[0], c[1], it["rx"], it["ry"], 180, 360), False))
                    self.paths.append((ellipse_pts(c[0], c[1], it["rx"], it["ry"], 0, 180), True))
                else:
                    self.paths.append((ellipse_pts(c[0], c[1], it["rx"], it["ry"]), dashed))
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
                    self.paths.append(([(tick, 0), (tick, 0.9)], False))
                    self.labels.append((str(tick).replace("-", "−"), tick, -2.8))
                for tick in it.get("yticks", []):
                    self.paths.append(([(0, tick), (0.9, tick)], False))
                    self.labels.append((str(tick).replace("-", "−"), -2.6, tick))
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
                # 远离重心，并避开与该点相连的线段方向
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
        for _, x, y in self.labels:
            xs += [x - 2.5, x + 2.5]; ys += [y - 2.5, y + 2.5]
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
        # 用 MM_ANISOTROPIC 把放大后的逻辑坐标映射回参考设备像素
        gdi32.SetMapMode.argtypes = [HDC, ctypes.c_int]
        gdi32.SetMapMode(hdc, 8)
        gdi32.SetWindowExtEx.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        gdi32.SetViewportExtEx.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        gdi32.SetWindowExtEx(hdc, int(sc * 1000), int(sc * 1000), None)
        gdi32.SetViewportExtEx(hdc, 1000, 1000, None)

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

        gdi32.SetBkMode(hdc, 1)
        gdi32.SetTextColor(hdc, 0)
        gdi32.SetTextAlign(hdc, 0)   # TA_LEFT|TA_TOP
        fh = int(FONT_MM * ppm_y * sc)
        def font(h, italic, face):
            return gdi32.CreateFontW(-h, 0, 0, 0, 400, int(italic), 0, 0, 1, 0, 0, 5, 0, face)
        f_it = font(fh, True, "Times New Roman")
        f_rm = font(fh, False, "Times New Roman")
        f_sub = font(int(fh * SUB_SCALE), False, "Times New Roman")
        f_cn = font(fh, False, "宋体")
        for text, x, y in self.labels:
            runs = self._runs(text)
            widths = []
            for s, kind in runs:
                gdi32.SelectObject(hdc, {"it": f_it, "rm": f_rm, "sub": f_sub, "cn": f_cn}[kind])
                sz = SIZE(); gdi32.GetTextExtentPoint32W(hdc, s, len(s), ctypes.byref(sz))
                widths.append(sz.cx)
            c = D((x, y))
            cx = c.x - sum(widths) // 2
            top = c.y - int(fh * 0.55)
            for (s, kind), w in zip(runs, widths):
                gdi32.SelectObject(hdc, {"it": f_it, "rm": f_rm, "sub": f_sub, "cn": f_cn}[kind])
                dy = int(fh * 0.55) if kind == "sub" else 0
                gdi32.TextOutW(hdc, cx, top + dy, s, len(s))
                cx += w
        for f in (f_it, f_rm, f_sub, f_cn):
            gdi32.DeleteObject(f)
        return gdi32.CloseEnhMetaFile(hdc)

    @staticmethod
    def _runs(text):
        """'A_1' -> [('A','it'),('1','sub')]；中文用宋体，数字/符号正体，字母斜体。"""
        runs, i = [], 0
        while i < len(text):
            ch = text[i]
            if ch == "_":
                j = i + 1
                if j < len(text) and text[j] == "{":
                    k = text.index("}", j)
                    runs.append((text[j + 1:k], "sub")); i = k + 1
                else:
                    runs.append((text[j], "sub")); i = j + 1
                continue
            kind = "cn" if "\u3400" <= ch <= "\u9fff" else ("it" if ch.isalpha() and ch.isascii() or ch in "αβγθπφ" else "rm")
            if runs and runs[-1][1] == kind:
                runs[-1] = (runs[-1][0] + ch, kind)
            else:
                runs.append((ch, kind))
            i += 1
        return runs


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


def paste_into_editer(title=None):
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
    time.sleep(0.38)
    # 单击正文页右侧空白区一次（严禁双击以免触发缩放）退出活动图形容器，使光标回到文字输入模式
    w = user32.GetSystemMetrics(0)
    h_scr = user32.GetSystemMetrics(1)
    cx = int(w * 0.69)
    cy = int(h_scr * 0.52)
    user32.SetCursorPos(cx, cy)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.03)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.15)
    return found[0][1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--out", required=True)
    ap.add_argument("--paste", action="store_true")
    ap.add_argument("--title")
    a = ap.parse_args()
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    with open(a.spec, encoding="utf-8") as f:
        spec = json.load(f)
    hemf = Fig(spec).write_emf(a.out)
    if not hemf:
        sys.exit("EMF 生成失败")
    print("EMF:", a.out)
    if a.paste:
        to_clipboard(hemf)
        print("已粘贴到:", paste_into_editer(a.title))
    gdi32.DeleteEnhMetaFile(hemf)


if __name__ == "__main__":
    main()
