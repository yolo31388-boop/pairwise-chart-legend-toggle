"""图表图例切换与坐标轴重算的核心模块。

修复的行为：
- 轴域按可见序列计算（clt_axis_visible）：隐藏序列不参与纵轴范围。
- 动画按状态快照（clt_snapshot_anim）：过渡期间 tooltip 与绘制帧
  读同一份快照，数值不会错位。
- 尺寸按容器重算（clt_container_resize）：图例换行导致容器高度变化后
  重新计算绘图区尺寸，右侧/底部不被裁掉。
- 重算按请求代次（clt_request_generation）：异步重算只应用最新一代
  的结果，旧结果不得覆盖新结果。
- 导出按当前状态（clt_export_state）：导出内容携带当前图例可见性。
- 图例按可访问标签（clt_accessible_label）：每个图例项提供 aria 标签。

load/build/render/validate/metrics/audit/fallback/determinism/replay
是把上述行为串起来的流水线入口。
"""

from copy import deepcopy

DEFAULT_WIDTH = 640
DEFAULT_HEIGHT = 360
LEGEND_ITEM_WIDTH = 96
LEGEND_ROW_HEIGHT = 24


# ---------------------------------------------------------------------------
# 输入规整
# ---------------------------------------------------------------------------

def _norm_series(payload):
    """把各种输入规整为序列列表 [{name, data, visible}]。"""
    if payload is None:
        payload = 3
    if isinstance(payload, int):
        n = max(1, payload)
        return [
            {
                "name": f"series-{i}",
                "data": [float((i + 1) * (j + 1)) for j in range(4)],
                "visible": True,
            }
            for i in range(n)
        ]
    if isinstance(payload, dict):
        raw = payload.get("series", [])
    else:
        raw = payload
    out = []
    for i, s in enumerate(raw):
        if isinstance(s, dict):
            out.append(
                {
                    "name": s.get("name", f"series-{i}"),
                    "data": [float(v) for v in s.get("data", [])],
                    "visible": bool(s.get("visible", True)),
                }
            )
        else:
            out.append(
                {
                    "name": f"series-{i}",
                    "data": [float(v) for v in s],
                    "visible": True,
                }
            )
    return out


def _norm_state(payload):
    """规整为完整状态 {series, width, height, generation}。"""
    if isinstance(payload, dict) and "series" in payload:
        return {
            "series": _norm_series(payload),
            "width": int(payload.get("width", DEFAULT_WIDTH)),
            "height": int(payload.get("height", DEFAULT_HEIGHT)),
            "generation": int(payload.get("generation", 0)),
        }
    return {
        "series": _norm_series(payload),
        "width": DEFAULT_WIDTH,
        "height": DEFAULT_HEIGHT,
        "generation": 0,
    }


# ---------------------------------------------------------------------------
# 六个核心修复点
# ---------------------------------------------------------------------------

def clt_axis_visible(payload):
    """轴域只按可见序列计算：隐藏序列的最大值不再把其余线压平。"""
    series = _norm_series(payload)
    visible = [s for s in series if s["visible"]]
    values = [v for s in visible for v in s["data"]]
    if not values:
        domain = (0.0, 0.0)
    else:
        lo, hi = min(values), max(values)
        if lo == hi:
            pad = abs(lo) * 0.1 or 1.0
            lo, hi = lo - pad, hi + pad
        domain = (lo, hi)
    return {
        "domain": domain,
        "visible": [s["name"] for s in visible],
        "hidden": [s["name"] for s in series if not s["visible"]],
    }


def clt_snapshot_anim(payload):
    """动画基于 from/to 两份不可变快照插值。

    过渡期间 tooltip 从绘制所用的同一份快照取数，图例切换触发重播
    时也不会指向旧序列。
    """
    if isinstance(payload, dict) and "from" in payload and "to" in payload:
        from_series = _norm_series(payload["from"])
        to_series = _norm_series(payload["to"])
        t = float(payload.get("t", 0.0))
    else:
        from_series = _norm_series(payload)
        to_series = _norm_series(payload)
        if to_series:
            to_series[0]["visible"] = not to_series[0]["visible"]
        t = 1.0
    t = min(1.0, max(0.0, t))

    snap_from = deepcopy(from_series)
    snap_to = deepcopy(to_series)
    to_by_name = {s["name"]: s for s in snap_to}

    frame = []
    for s in snap_from:
        target = to_by_name.get(s["name"], s)
        n = max(len(s["data"]), len(target["data"]))
        a = s["data"] + [0.0] * (n - len(s["data"]))
        b = target["data"] + [0.0] * (n - len(target["data"]))
        frame.append(
            {
                "name": s["name"],
                "data": [x + (y - x) * t for x, y in zip(a, b)],
                # 可见性按目标快照，避免动画期间序列半隐半现
                "visible": target["visible"],
            }
        )
    # tooltip 与帧使用同一份插值结果，数值始终对得上
    tooltip = {
        s["name"]: (s["data"][-1] if s["data"] else None)
        for s in frame
        if s["visible"]
    }
    return {"t": t, "frame": frame, "tooltip": tooltip}


def clt_container_resize(payload):
    """容器尺寸重算：图例换行后按新的容器高度重算绘图区，不被裁切。"""
    if isinstance(payload, dict):
        width = int(payload.get("width", DEFAULT_WIDTH))
        height = int(payload.get("height", DEFAULT_HEIGHT))
        items = payload.get("legend")
        if items is None:
            items = [s["name"] for s in _norm_series(payload)]
        item_width = int(payload.get("item_width", LEGEND_ITEM_WIDTH))
        row_height = int(payload.get("row_height", LEGEND_ROW_HEIGHT))
    else:
        width, height = DEFAULT_WIDTH, DEFAULT_HEIGHT
        items = [s["name"] for s in _norm_series(payload)]
        item_width, row_height = LEGEND_ITEM_WIDTH, LEGEND_ROW_HEIGHT

    per_row = max(1, width // max(1, item_width))
    rows = max(1, -(-len(items) // per_row)) if items else 0
    legend_height = rows * row_height
    plot_height = max(0, height - legend_height)
    return {
        "width": width,
        "height": height,
        "legend_rows": rows,
        "legend_height": legend_height,
        "plot": {"width": width, "height": plot_height},
        "clipped": plot_height <= 0,
    }


def clt_request_generation(payload):
    """异步重算按请求代次：只有最新一代的结果允许落地。

    模拟 n 次连续触发、旧请求后返回的场景，返回最终生效的代次与结果。
    """
    if isinstance(payload, dict):
        n = int(payload.get("requests", 3))
    elif isinstance(payload, int):
        n = max(1, payload)
    else:
        n = 3

    state = {"generation": 0, "applied": None}

    def request():
        state["generation"] += 1
        return state["generation"]

    def apply(gen, result):
        # 旧代次的结果直接丢弃，不得覆盖更新的结果
        if gen < state["generation"]:
            return False
        state["applied"] = (gen, result)
        return True

    issued = [request() for _ in range(n)]
    # 旧请求后返回（乱序完成：最新的先回，最旧的最后回）
    for gen in sorted(issued, reverse=True):
        apply(gen, f"result-for-gen-{gen}")
    return {
        "latest_generation": state["generation"],
        "applied": state["applied"],
        "stale_dropped": n - 1,
    }


def clt_export_state(payload):
    """导出按当前状态：导出内容携带图例可见性与按可见序列算的轴域。"""
    state = _norm_state(payload)
    axis = clt_axis_visible(state["series"])
    return {
        "width": state["width"],
        "height": state["height"],
        "legend": {"selected": {s["name"]: s["visible"] for s in state["series"]}},
        "series": [s for s in state["series"] if s["visible"]],
        "domain": axis["domain"],
    }


def clt_accessible_label(payload):
    """图例项的可访问标签：名称 + 当前状态 + 操作提示。"""
    if isinstance(payload, dict) and "name" in payload:
        s = {
            "name": payload["name"],
            "visible": bool(payload.get("visible", True)),
        }
        state_text = "已显示" if s["visible"] else "已隐藏"
        return {
            "role": "button",
            "aria-pressed": s["visible"],
            "aria-label": f"序列 {s['name']}，{state_text}，按回车切换显示",
        }
    series = _norm_series(payload)
    return [
        clt_accessible_label({"name": s["name"], "visible": s["visible"]})
        for s in series
    ]


# ---------------------------------------------------------------------------
# 流水线入口
# ---------------------------------------------------------------------------

def load_legendtoggle(payload):
    """加载并规整输入为内部状态。"""
    return _norm_state(payload)


def build_legendtoggle(state):
    """由状态构建视图：轴域、布局、可访问标签。"""
    state = _norm_state(state)
    axis = clt_axis_visible(state["series"])
    layout = clt_container_resize(
        {
            "width": state["width"],
            "height": state["height"],
            "legend": [s["name"] for s in state["series"]],
        }
    )
    return {
        "state": state,
        "domain": axis["domain"],
        "visible": axis["visible"],
        "layout": layout,
        "legend": [
            clt_accessible_label({"name": s["name"], "visible": s["visible"]})
            for s in state["series"]
        ],
    }


def render_legendtoggle(view):
    """把视图渲染为确定性的 SVG 文本（仅绘制可见序列）。"""
    if not isinstance(view, dict) or "state" not in view:
        view = build_legendtoggle(view)
    layout = view["layout"]
    lo, hi = view["domain"]
    span = (hi - lo) or 1.0
    w, h = layout["plot"]["width"], layout["plot"]["height"]
    parts = [
        f'<svg width="{layout["width"]}" height="{layout["height"]}" '
        f'role="img" aria-label="legend toggle chart">'
    ]
    for s in view["state"]["series"]:
        if not s["visible"] or not s["data"]:
            continue
        n = len(s["data"])
        pts = " ".join(
            f"{(i / max(1, n - 1)) * w:.2f},{h - ((v - lo) / span) * h:.2f}"
            for i, v in enumerate(s["data"])
        )
        parts.append(f'<polyline data-name="{s["name"]}" points="{pts}"/>')
    parts.append("</svg>")
    return {"svg": "".join(parts), "view": view}


def validate_legendtoggle(view):
    """校验视图不变量：轴域覆盖可见数据、尺寸非负、标签齐全。"""
    if not isinstance(view, dict) or "state" not in view:
        view = build_legendtoggle(view)
    errors = []
    lo, hi = view["domain"]
    values = [
        v for s in view["state"]["series"] if s["visible"] for v in s["data"]
    ]
    if values and not (lo <= min(values) and max(values) <= hi):
        errors.append("domain does not cover visible data")
    if view["layout"]["plot"]["height"] < 0 or view["layout"]["plot"]["width"] < 0:
        errors.append("negative plot size")
    if len(view["legend"]) != len(view["state"]["series"]):
        errors.append("missing accessible labels")
    for item in view["legend"]:
        if not item.get("aria-label"):
            errors.append("legend item without aria-label")
    return {"ok": not errors, "errors": errors}


def metrics_legendtoggle(view):
    """统计指标：可见/隐藏序列数、轴域跨度、图例行数。"""
    if not isinstance(view, dict) or "state" not in view:
        view = build_legendtoggle(view)
    lo, hi = view["domain"]
    total = len(view["state"]["series"])
    visible = len(view["visible"])
    return {
        "series_total": total,
        "series_visible": visible,
        "series_hidden": total - visible,
        "domain_span": hi - lo,
        "legend_rows": view["layout"]["legend_rows"],
    }


def audit_legendtoggle(payload):
    """完整跑一遍流水线并汇总报告。"""
    state = load_legendtoggle(payload)
    view = build_legendtoggle(state)
    rendered = render_legendtoggle(view)
    check = validate_legendtoggle(view)
    return {
        "ok": check["ok"],
        "errors": check["errors"],
        "metrics": metrics_legendtoggle(view),
        "export": clt_export_state(state),
        "svg_length": len(rendered["svg"]),
    }


def fallback_legendtoggle(payload):
    """输入无法解析时返回安全的默认视图，而不是抛错。"""
    try:
        return build_legendtoggle(load_legendtoggle(payload))
    except Exception:
        return build_legendtoggle(load_legendtoggle(1))


def determinism_legendtoggle(payload):
    """同一输入跑两遍，结果必须完全一致。"""
    first = render_legendtoggle(build_legendtoggle(load_legendtoggle(payload)))["svg"]
    second = render_legendtoggle(build_legendtoggle(load_legendtoggle(payload)))["svg"]
    return {"deterministic": first == second, "svg": first}


def replay_legendtoggle(events):
    """重放一串图例切换事件，返回最终状态；每次切换递增请求代次。"""
    if isinstance(events, int):
        # 生成 events 次确定性切换：依次切换各序列
        n = max(1, events)
        state = load_legendtoggle(3)
        events = [
            {"toggle": state["series"][i % len(state["series"])]["name"]}
            for i in range(n)
        ]
    else:
        state = load_legendtoggle(events.get("state", 3) if isinstance(events, dict) else 3)
        if isinstance(events, dict):
            events = events.get("events", [])
    for ev in events:
        name = ev.get("toggle")
        for s in state["series"]:
            if s["name"] == name:
                s["visible"] = not s["visible"]
        state["generation"] += 1  # 每次切换都是新一代请求
    return state
