"""Reviewable SVG gate overlays using only the standard library."""

import argparse
from html import escape
from pathlib import Path

from experiments.crossing_flow.config import load_config


def _number(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _clip_segment_to_viewport(ax, ay, bx, by, width, height):
    """Return the visible part of a segment without changing its rendered geometry."""
    dx, dy = bx - ax, by - ay
    entering, leaving = 0.0, 1.0
    for direction, distance in (
        (-dx, ax), (dx, width - ax),
        (-dy, ay), (dy, height - ay),
    ):
        if direction == 0:
            if distance < 0:
                return None
            continue
        ratio = distance / direction
        if direction < 0:
            entering = max(entering, ratio)
        else:
            leaving = min(leaving, ratio)
        if entering > leaving:
            return None
    return (
        ax if entering == 0 else ax + entering * dx,
        ay if entering == 0 else ay + entering * dy,
        bx if leaving == 1 else ax + leaving * dx,
        by if leaving == 1 else ay + leaving * dy,
    )


def render_gate_overlay(config, output_path, width=1920, height=1080, background=None):
    if width <= 0 or height <= 0:
        raise ValueError("overlay dimensions must be positive")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="context-stroke"/></marker></defs>',
        f'<rect width="{width}" height="{height}" fill="#111827"/>',
    ]
    if background:
        lines.append(f'<image href="{escape(str(background), quote=True)}" x="0" y="0" width="{width}" height="{height}" preserveAspectRatio="none" opacity="0.75"/>')
    lines.extend([
        '<rect x="0" y="0" width="100%" height="106" fill="#111827" fill-opacity="0.9"/>',
        f'<text data-role="overlay-title" x="18" y="28" fill="white" font-family="monospace" font-size="22">{escape(config["camera_view"])} | {escape(config["config_version"])}</text>',
        '<text data-role="legend" x="18" y="58" fill="white" font-family="monospace" font-size="18">green = entry toward junction | orange = exit away from junction | dashed = hysteresis</text>',
        '<text data-role="legend" x="18" y="86" fill="white" font-family="monospace" font-size="18">paired lines are separated only for readability; data-source-* preserves physical gate geometry</text>',
    ])
    roi_points = " ".join(f"{_number(point[0])},{_number(point[1])}" for point in config["movement_roi"])
    lines.append(f'<polygon data-role="movement-roi" points="{roi_points}" fill="#60a5fa" fill-opacity="0.06" stroke="#60a5fa" stroke-dasharray="8 5"/>')

    geometry_groups = {}
    for index, gate in enumerate(config["gates"]):
        endpoints = sorted((tuple(gate["start"]), tuple(gate["end"])))
        geometry_groups.setdefault(tuple(endpoints), []).append(index)
    display_offsets = [(0.0, 0.0)] * len(config["gates"])
    for indices in geometry_groups.values():
        movements = {config["gates"][index]["movement"] for index in indices}
        if len(indices) != 2 or movements != {"entry", "exit"}:
            continue
        reference = next(
            config["gates"][index] for index in indices
            if config["gates"][index]["movement"] == "entry"
        )
        ax, ay = reference["start"]
        bx, by = reference["end"]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5
        nx, ny = -dy / length, dx / length
        for index in indices:
            offset = -8.0 if config["gates"][index]["movement"] == "entry" else 8.0
            display_offsets[index] = (nx * offset, ny * offset)

    for index, gate in enumerate(config["gates"]):
        ax, ay = gate["start"]
        bx, by = gate["end"]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5
        nx, ny = -dy / length, dx / length
        display_x, display_y = display_offsets[index]
        color = "#22c55e" if gate["movement"] == "entry" else "#f97316"
        gate_id = escape(gate["gate_id"], quote=True)
        for offset in (-gate["hysteresis_px"], gate["hysteresis_px"]):
            ox, oy = nx * offset, ny * offset
            source = (ax + ox, ay + oy, bx + ox, by + oy)
            displayed = (
                source[0] + display_x, source[1] + display_y,
                source[2] + display_x, source[3] + display_y,
            )
            lines.append(
                f'<line data-role="hysteresis" data-gate-id="{gate_id}" x1="{_number(displayed[0])}" y1="{_number(displayed[1])}" x2="{_number(displayed[2])}" y2="{_number(displayed[3])}" data-source-x1="{_number(source[0])}" data-source-y1="{_number(source[1])}" data-source-x2="{_number(source[2])}" data-source-y2="{_number(source[3])}" stroke="{color}" stroke-opacity="0.45" stroke-dasharray="5 4"/>'
            )
        displayed_gate = (
            ax + display_x, ay + display_y,
            bx + display_x, by + display_y,
        )
        lines.append(
            f'<line data-role="gate" data-gate-id="{gate_id}" x1="{_number(displayed_gate[0])}" y1="{_number(displayed_gate[1])}" x2="{_number(displayed_gate[2])}" y2="{_number(displayed_gate[3])}" data-source-x1="{_number(ax)}" data-source-y1="{_number(ay)}" data-source-x2="{_number(bx)}" data-source-y2="{_number(by)}" data-display-offset-x="{_number(display_x)}" data-display-offset-y="{_number(display_y)}" stroke="{color}" stroke-width="3"/>'
        )
        visible = _clip_segment_to_viewport(*displayed_gate, width, height)
        if visible is None:
            continue
        was_clipped = visible != displayed_gate
        expected = gate["inward_sign"] if gate["movement"] == "entry" else -gate["inward_sign"]
        mx, my = (visible[0] + visible[2]) / 2, (visible[1] + visible[3]) / 2
        start_x, start_y = mx, my
        direction_x, direction_y = nx * expected, ny * expected
        arrow_length = 60.0
        if was_clipped:
            if my < 106:
                arrow_length = 0.0
            for component, start, lower, upper in (
                (direction_x, start_x, 0.0, float(width)),
                (direction_y, start_y, 106.0, float(height)),
            ):
                if component > 0:
                    arrow_length = min(arrow_length, (upper - start) / component)
                elif component < 0:
                    arrow_length = min(arrow_length, (lower - start) / component)
        end_x, end_y = start_x + direction_x * arrow_length, start_y + direction_y * arrow_length
        if arrow_length > 0:
            lines.append(
                f'<line data-role="direction" data-gate-id="{gate_id}" x1="{_number(start_x)}" y1="{_number(start_y)}" x2="{_number(end_x)}" y2="{_number(end_y)}" stroke="{color}" stroke-width="2" marker-end="url(#arrow)"/>'
            )
        offset_length = (display_x * display_x + display_y * display_y) ** 0.5
        if offset_length:
            label_x = mx + 6 + display_x / offset_length * 20
            label_y = my + display_y / offset_length * 20
        else:
            label_x, label_y = mx + 6, my - 6
        label_text = f'{gate["gate_id"]} | {gate["arm_id"]} {gate["movement"]}'
        font_size = 18.0
        label_width = len(label_text) * font_size * 0.6
        available_width = max(0.0, width - 12.0)
        if label_width > available_width and label_text:
            font_size = available_width / (len(label_text) * 0.6)
            label_width = available_width
        anchor = "end" if label_x + label_width > width - 6 else "start"
        if anchor == "end":
            label_x = min(max(label_x, label_width + 6), width - 6)
        else:
            label_x = max(6.0, min(label_x, width - 6 - label_width))
        minimum_y = 106 + font_size if was_clipped else font_size
        label_y = max(minimum_y, min(label_y, height - 6))
        lines.append(
            f'<text x="{_number(label_x)}" y="{_number(label_y)}" text-anchor="{anchor}" fill="{color}" stroke="#111827" stroke-width="3" paint-order="stroke" font-family="monospace" font-size="{_number(font_size)}">{escape(label_text)}</text>'
        )
    lines.append('</svg>')
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render configured gates and expected crossing arrows as SVG")
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--background", help="optional source-frame URI or path reference embedded in the SVG")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    render_gate_overlay(config, args.output, args.width, args.height, args.background)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
