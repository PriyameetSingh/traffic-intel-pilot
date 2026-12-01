"""Reviewable SVG gate overlays using only the standard library."""

import argparse
from html import escape
from pathlib import Path

from experiments.crossing_flow.config import load_config


def _number(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")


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
    lines.append(f'<text x="12" y="22" fill="white" font-family="monospace" font-size="14">{escape(config["camera_view"])} | {escape(config["config_version"])}</text>')
    roi_points = " ".join(f"{_number(point[0])},{_number(point[1])}" for point in config["movement_roi"])
    lines.append(f'<polygon data-role="movement-roi" points="{roi_points}" fill="#60a5fa" fill-opacity="0.06" stroke="#60a5fa" stroke-dasharray="8 5"/>')
    for gate in config["gates"]:
        ax, ay = gate["start"]
        bx, by = gate["end"]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5
        nx, ny = -dy / length, dx / length
        color = "#22c55e" if gate["movement"] == "entry" else "#f97316"
        gate_id = escape(gate["gate_id"], quote=True)
        for offset in (-gate["hysteresis_px"], gate["hysteresis_px"]):
            ox, oy = nx * offset, ny * offset
            lines.append(
                f'<line data-role="hysteresis" data-gate-id="{gate_id}" x1="{_number(ax + ox)}" y1="{_number(ay + oy)}" x2="{_number(bx + ox)}" y2="{_number(by + oy)}" stroke="{color}" stroke-opacity="0.45" stroke-dasharray="5 4"/>'
            )
        lines.append(
            f'<line data-role="gate" data-gate-id="{gate_id}" x1="{_number(ax)}" y1="{_number(ay)}" x2="{_number(bx)}" y2="{_number(by)}" stroke="{color}" stroke-width="3"/>'
        )
        expected = gate["inward_sign"] if gate["movement"] == "entry" else -gate["inward_sign"]
        mx, my = (ax + bx) / 2, (ay + by) / 2
        start_x, start_y = mx - nx * expected * 30, my - ny * expected * 30
        end_x, end_y = mx + nx * expected * 30, my + ny * expected * 30
        lines.append(
            f'<line data-role="direction" data-gate-id="{gate_id}" x1="{_number(start_x)}" y1="{_number(start_y)}" x2="{_number(end_x)}" y2="{_number(end_y)}" stroke="{color}" stroke-width="2" marker-end="url(#arrow)"/>'
        )
        label = escape(f'{gate["gate_id"]} | {gate["arm_id"]} {gate["movement"]}')
        lines.append(f'<text x="{_number(mx + 6)}" y="{_number(my - 6)}" fill="{color}" font-family="monospace" font-size="13">{label}</text>')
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
