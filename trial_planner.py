"""
6G spectrum band planner.

Compares the candidate trial bands (n105 ~600 MHz, 6425-7125 MHz, 7.1-8.4 GHz)
on propagation, link budget, 128T128R massive-MIMO gain and resulting coverage,
to support the Tech WG -> Spectrum WG Liaison Statement (14th Tech WG, item 2).

Outputs (no third-party packages required):
  - console comparison table
  - results CSV
  - self-contained SVG charts: path loss vs distance, and cell range per band

Usage:
  python trial_planner.py                         # mobile + FWA, defaults
  python trial_planner.py --service fwa
  python trial_planner.py --rain 25 --area 1000   # 25 mm/h rain, 1000 km^2
"""

import argparse
import csv
import os

from bands import build_scenarios
from propagation import MODELS, gaseous_atten_db_per_km, rain_atten_db_per_km
from radio import evaluate

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")

COLORS = ["#1f6feb", "#d29922", "#cf222e", "#2da44e", "#8250df"]


def run(service, rain_mmph, area_km2):
    scns = build_scenarios(service)
    rows = []
    for s in scns:
        s.rain_rate_mmph = rain_mmph
        rows.append(evaluate(s, deploy_area_km2=area_km2))
    return scns, rows


def print_table(title, rows):
    print(f"\n=== {title} ===")
    hdr = ["Band", "fc(GHz)", "BW(MHz)", "ArrGain(dBi)", "EIRP(dBm)",
           "Limit", "Range(km)", "EdgeSINR", "EdgeMbps", "PeakMbps",
           "Sites/100km2"]
    widths = [26, 8, 8, 13, 10, 6, 10, 9, 9, 9, 13]
    line = "".join(h.ljust(w) for h, w in zip(hdr, widths))
    print(line)
    print("-" * len(line))
    for r in rows:
        cells = [
            r["scenario"][:25],
            f"{r['fc_ghz']:.3f}",
            f"{r['bw_mhz']:.0f}",
            f"{r['bs_array_gain_dbi']:.1f}",
            f"{r['bs_eirp_dbm']:.1f}",
            r["limiting_link"],
            f"{r['cell_range_m']/1000:.2f}" + ("*" if r["range_capped_at_model_validity"] else ""),
            f"{r['sinr_edge_db']:.1f}",
            f"{r['rate_edge_mbps']:.0f}",
            f"{r['rate_peak_mbps']:.0f}",
            f"{r['sites_per_100km2']:.1f}",
        ]
        print("".join(c.ljust(w) for c, w in zip(cells, widths)))
    if any(r["range_capped_at_model_validity"] for r in rows):
        print("  * range capped at the model validity / radio-horizon limit "
              "(true reach may be larger; calibrate or use field data)")
    if rows and "sites_for_area" in rows[0]:
        print(f"\nSites to cover {rows[0]['deploy_area_km2']:.0f} km^2:")
        for r in rows:
            print(f"  {r['scenario'][:40]:42} {r['sites_for_area']:>8} sites")


def write_csv(path, all_rows):
    keys = list(all_rows[0].keys())
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in all_rows:
            w.writerow(r)


# ---------------- pure-Python SVG charts (no matplotlib needed) -------------

def _svg_header(w, h, title):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'font-family="Segoe UI, Arial, sans-serif">',
        f'<rect width="{w}" height="{h}" fill="white"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-size="17" '
        f'font-weight="bold">{title}</text>',
    ]


def path_loss_svg(scns, path, dmax_m=10000.0, n=120):
    W, H = 820, 480
    L, R, T, B = 70, 200, 50, 60
    pw, ph = W - L - R, H - T - B
    dists = [10.0 + (dmax_m - 10.0) * i / (n - 1) for i in range(n)]
    # evaluate each band
    series = []
    pl_min, pl_max = 1e9, -1e9
    for s in scns:
        model = MODELS[s.model]
        gas = gaseous_atten_db_per_km(s.fc_ghz)
        rain = rain_atten_db_per_km(s.fc_ghz, s.rain_rate_mmph)
        ys = []
        for d in dists:
            pl = model(d, s.fc_ghz, **s.geom) + (gas + rain) * (d / 1000.0)
            ys.append(pl)
            pl_min = min(pl_min, pl)
            pl_max = max(pl_max, pl)
        series.append((s.name, ys))
    pl_min = (int(pl_min / 10) * 10) - 10
    pl_max = (int(pl_max / 10) * 10) + 10

    def sx(d):
        return L + pw * (d - 10.0) / (dmax_m - 10.0)

    def sy(pl):
        return T + ph * (1 - (pl - pl_min) / (pl_max - pl_min))

    svg = _svg_header(W, H, "TR 38.901 path loss vs distance")
    # axes
    svg.append(f'<line x1="{L}" y1="{T}" x2="{L}" y2="{T+ph}" stroke="#444"/>')
    svg.append(f'<line x1="{L}" y1="{T+ph}" x2="{L+pw}" y2="{T+ph}" stroke="#444"/>')
    # y grid/labels
    steps = 6
    for i in range(steps + 1):
        pl = pl_min + (pl_max - pl_min) * i / steps
        y = sy(pl)
        svg.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L+pw}" y2="{y:.1f}" '
                   f'stroke="#eee"/>')
        svg.append(f'<text x="{L-8}" y="{y+4:.1f}" text-anchor="end" '
                   f'font-size="11">{pl:.0f}</text>')
    svg.append(f'<text x="20" y="{T+ph/2}" font-size="12" '
               f'transform="rotate(-90 20 {T+ph/2})" text-anchor="middle">'
               f'Path loss (dB)</text>')
    # x labels
    for i in range(6):
        d = 10.0 + (dmax_m - 10.0) * i / 5
        x = sx(d)
        svg.append(f'<line x1="{x:.1f}" y1="{T+ph}" x2="{x:.1f}" y2="{T+ph+5}" '
                   f'stroke="#444"/>')
        svg.append(f'<text x="{x:.1f}" y="{T+ph+20}" text-anchor="middle" '
                   f'font-size="11">{d/1000:.1f}</text>')
    svg.append(f'<text x="{L+pw/2}" y="{H-15}" text-anchor="middle" '
               f'font-size="12">Distance (km)</text>')
    # series
    for idx, (name, ys) in enumerate(series):
        col = COLORS[idx % len(COLORS)]
        pts = " ".join(f"{sx(d):.1f},{sy(pl):.1f}" for d, pl in zip(dists, ys))
        svg.append(f'<polyline points="{pts}" fill="none" stroke="{col}" '
                   f'stroke-width="2.2"/>')
        ly = T + 20 + idx * 20
        svg.append(f'<line x1="{L+pw+12}" y1="{ly}" x2="{L+pw+34}" y2="{ly}" '
                   f'stroke="{col}" stroke-width="3"/>')
        svg.append(f'<text x="{L+pw+38}" y="{ly+4}" font-size="11">'
                   f'{name[:30]}</text>')
    svg.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(svg))


def range_bar_svg(rows, path, title):
    W, H = 760, 440
    L, R, T, B = 70, 40, 50, 110
    pw, ph = W - L - R, H - T - B
    vals = [r["cell_range_m"] / 1000.0 for r in rows]
    vmax = (max(vals) * 1.15) if vals else 1.0
    svg = _svg_header(W, H, title)
    svg.append(f'<line x1="{L}" y1="{T}" x2="{L}" y2="{T+ph}" stroke="#444"/>')
    svg.append(f'<line x1="{L}" y1="{T+ph}" x2="{L+pw}" y2="{T+ph}" stroke="#444"/>')
    for i in range(6):
        v = vmax * i / 5
        y = T + ph * (1 - i / 5)
        svg.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L+pw}" y2="{y:.1f}" '
                   f'stroke="#eee"/>')
        svg.append(f'<text x="{L-8}" y="{y+4:.1f}" text-anchor="end" '
                   f'font-size="11">{v:.1f}</text>')
    svg.append(f'<text x="20" y="{T+ph/2}" font-size="12" '
               f'transform="rotate(-90 20 {T+ph/2})" text-anchor="middle">'
               f'Cell range (km)</text>')
    bw = pw / (len(rows) * 1.6)
    for i, r in enumerate(rows):
        x = L + pw * (i + 0.3) / len(rows)
        v = r["cell_range_m"] / 1000.0
        bh = ph * v / vmax
        col = COLORS[i % len(COLORS)]
        svg.append(f'<rect x="{x:.1f}" y="{T+ph-bh:.1f}" width="{bw:.1f}" '
                   f'height="{bh:.1f}" fill="{col}"/>')
        svg.append(f'<text x="{x+bw/2:.1f}" y="{T+ph-bh-6:.1f}" '
                   f'text-anchor="middle" font-size="11">{v:.2f} km '
                   f'({r["limiting_link"]})</text>')
        label = f"{r['fc_ghz']:.3f} GHz"
        svg.append(f'<text x="{x+bw/2:.1f}" y="{T+ph+18:.1f}" '
                   f'text-anchor="middle" font-size="11">{label}</text>')
    svg.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(svg))


def main():
    ap = argparse.ArgumentParser(description="6G spectrum band planner")
    ap.add_argument("--service", choices=["mobile", "fwa", "fwa_long", "both"],
                    default="both")
    ap.add_argument("--rain", type=float, default=0.0,
                    help="rain rate mm/h (ITU-R P.838 fade study)")
    ap.add_argument("--area", type=float, default=None,
                    help="deployment area km^2 to size site count")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    services = ["mobile", "fwa"] if args.service == "both" else [args.service]

    all_rows = []
    for svc in services:
        scns, rows = run(svc, args.rain, args.area)
        title = f"{svc.upper()}  (rain={args.rain:.0f} mm/h)"
        print_table(title, rows)
        all_rows.extend(rows)
        path_loss_svg(scns, os.path.join(OUT_DIR, f"pathloss_{svc}.svg"))
        range_bar_svg(rows, os.path.join(OUT_DIR, f"range_{svc}.svg"),
                      f"Cell range by band - {svc.upper()}")

    csv_path = os.path.join(OUT_DIR, "trial_band_comparison.csv")
    write_csv(csv_path, all_rows)
    print(f"\nWrote: {csv_path}")
    print(f"Wrote SVG charts to: {OUT_DIR}")
    print("\nNote: numbers are model estimates (3GPP TR 38.901, ITU-R "
          "P.676/P.838) for band comparison, not a substitute for field trials.")


if __name__ == "__main__":
    main()
