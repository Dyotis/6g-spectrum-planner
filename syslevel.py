"""
System-level multi-cell simulator for 6G spectrum bands.

Drops a hexagonal grid of base stations, evaluates downlink SINR on a fine grid
of user locations accounting for **interference from every other cell**, and
produces network statistics + SVG heatmaps. This is the tool that turns the
single-link planner into a real coverage/capacity picture.

Interference model (documented, first-order, ONE dominant knob):
  - The serving cell beamforms toward the user => full 128T128R array gain.
  - Interfering cells beam toward *their own* users, so toward an arbitrary
    user they present LESS gain. How much less is the `bf_isolation_db` knob:
        interferer_gain = serving_array_gain - bf_isolation_db
    bf_isolation = 0  -> interferers at full array gain (reuse-1, pessimistic)
    bf_isolation = 21 -> interferers at per-element gain (optimistic bound)
    default 12 dB     -> balanced; CALIBRATE this against trial measurements.
    SINR is highly sensitive to this single parameter - it is reported, never
    hidden.
  - Median SINR (no shadow fading); penetration applied to signal+interference.

Statistics are taken only from users served by the centre cell of a 2-ring
(19-site) layout, so every evaluated user is fully surrounded by interferers
(no optimistic edge effect). The heatmap still renders the whole layout.

No third-party packages. Deterministic (grid of users, no RNG).
"""

import argparse
import math
import os

from bands import build_scenarios, BANDS
from propagation import MODELS, gaseous_atten_db_per_km, rain_atten_db_per_km
from radio import thermal_noise_dbm

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


# ---------------------------------------------------------------- geometry
def hex_layout(isd_m, n_rings=2):
    """Centres of a hexagonal site grid; nearest-neighbour spacing = isd_m."""
    sites = []
    for q in range(-n_rings, n_rings + 1):
        for r in range(-n_rings, n_rings + 1):
            if max(abs(q), abs(r), abs(q + r)) <= n_rings:
                x = isd_m * (q + r / 2.0)
                y = isd_m * (math.sqrt(3) / 2.0) * r
                sites.append((x, y))
    return sites


# ------------------------------------------------------------ propagation
def _atten(scn):
    return (gaseous_atten_db_per_km(scn.fc_ghz)
            + rain_atten_db_per_km(scn.fc_ghz, scn.rain_rate_mmph))


def _path_loss(scn, d2d, extra_db_per_km):
    d2d = max(d2d, 10.0)
    pl = MODELS[scn.model](d2d, scn.fc_ghz, **scn.geom)
    return pl + extra_db_per_km * (d2d / 1000.0)


def _rx_base_dbm(scn, pl_db, gain_dbi):
    """Received power for a given BS antenna gain (signal or interferer)."""
    return (scn.bs_tx_power_dbm + gain_dbi - scn.bs_feeder_loss_db
            + scn.ue_gain_dbi - scn.penetration_db - pl_db)


# --------------------------------------------------------------- per-user
def user_result(scn, sites, ux, uy, atten, noise_mw, interf_gain_dbi):
    g_arr = scn.bs_array_gain()
    sig_dbm = []      # if this site serves (beamformed, full array gain)
    intf_dbm = []     # contribution if interfering (reduced gain, see knob)
    for (sx, sy) in sites:
        d = math.hypot(ux - sx, uy - sy)
        pl = _path_loss(scn, d, atten)
        sig_dbm.append(_rx_base_dbm(scn, pl, g_arr))
        intf_dbm.append(_rx_base_dbm(scn, pl, interf_gain_dbi))
    serving = max(range(len(sites)), key=lambda i: sig_dbm[i])
    s_mw = 10.0 ** (sig_dbm[serving] / 10.0)
    i_mw = sum(10.0 ** (intf_dbm[i] / 10.0)
               for i in range(len(sites)) if i != serving)
    sinr_db = 10.0 * math.log10(s_mw / (i_mw + noise_mw))
    return serving, sinr_db


def throughput_mbps(scn, sinr_db):
    se = min(math.log2(1.0 + 10.0 ** (sinr_db / 10.0)), scn.se_max_per_layer)
    return se * scn.n_layers * scn.bw_hz * (1.0 - scn.overhead) / 1e6


# --------------------------------------------------------------- simulate
def simulate(scn, isd_m, n_rings=2, grid=121, bf_isolation_db=12.0):
    sites = hex_layout(isd_m, n_rings)
    centre = min(range(len(sites)),
                 key=lambda i: math.hypot(*sites[i]))
    atten = _atten(scn)
    noise_mw = 10.0 ** (thermal_noise_dbm(scn.bw_hz, scn.ue_nf_db) / 10.0)
    interf_gain = scn.bs_array_gain() - bf_isolation_db

    span = isd_m * (n_rings + 0.5)
    heat = []          # (ux, uy, sinr, serving)
    centre_sinr = []   # SINR of users served by the centre cell
    for iy in range(grid):
        uy = -span + 2 * span * iy / (grid - 1)
        for ix in range(grid):
            ux = -span + 2 * span * ix / (grid - 1)
            serving, sinr = user_result(scn, sites, ux, uy, atten, noise_mw, interf_gain)
            heat.append((ux, uy, sinr, serving))
            if serving == centre:
                centre_sinr.append(sinr)
    centre_sinr.sort()
    return sites, heat, centre_sinr, span


def _pct(sorted_vals, p):
    if not sorted_vals:
        return float("nan")
    k = min(len(sorted_vals) - 1, max(0, int(round(p / 100.0 * (len(sorted_vals) - 1)))))
    return sorted_vals[k]


def stats(scn, centre_sinr):
    cov = sum(1 for s in centre_sinr if s >= scn.required_sinr_db) / max(1, len(centre_sinr))
    p5, p50, p95 = (_pct(centre_sinr, 5), _pct(centre_sinr, 50), _pct(centre_sinr, 95))
    return {
        "users_in_centre_cell": len(centre_sinr),
        "coverage_pct": 100.0 * cov,
        "sinr_p5_db": p5, "sinr_p50_db": p50, "sinr_p95_db": p95,
        "rate_edge_mbps": throughput_mbps(scn, p5),     # 5%-ile = cell edge
        "rate_median_mbps": throughput_mbps(scn, p50),
    }


# ------------------------------------------------------------------ SVG
def _color(t):
    t = max(0.0, min(1.0, t))
    stops = [(0, 0, 160), (0, 160, 220), (0, 180, 0), (235, 200, 0), (210, 0, 0)]
    seg = t * (len(stops) - 1)
    i = min(int(seg), len(stops) - 2)
    f = seg - i
    a, b = stops[i], stops[i + 1]
    return tuple(int(a[k] + f * (b[k] - a[k])) for k in range(3))


def heatmap_svg(scn, sites, heat, span, path, grid, smin=-10.0, smax=30.0):
    W = H = 620
    M = 50
    plot = W - 2 * M
    cell = plot / grid

    def sx(x):
        return M + plot * (x + span) / (2 * span)

    def sy(y):
        return M + plot * (1 - (y + span) / (2 * span))

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H+70}" '
           f'font-family="Segoe UI, Arial, sans-serif">',
           f'<rect width="{W}" height="{H+70}" fill="white"/>',
           f'<text x="{W/2}" y="26" text-anchor="middle" font-size="16" '
           f'font-weight="bold">Downlink SINR map - {scn.name[:46]}</text>']
    for (ux, uy, sinr, _serv) in heat:
        r, g, b = _color((sinr - smin) / (smax - smin))
        svg.append(f'<rect x="{sx(ux)-cell/2:.1f}" y="{sy(uy)-cell/2:.1f}" '
                   f'width="{cell+1:.1f}" height="{cell+1:.1f}" '
                   f'fill="rgb({r},{g},{b})"/>')
    for (sxp, syp) in sites:
        svg.append(f'<circle cx="{sx(sxp):.1f}" cy="{sy(syp):.1f}" r="4" '
                   f'fill="white" stroke="black" stroke-width="1.3"/>')
    # colour-bar legend
    lx, ly, lw, lh = M, H + 22, plot, 14
    n = 60
    for i in range(n):
        r, g, b = _color(i / (n - 1))
        svg.append(f'<rect x="{lx + lw*i/n:.1f}" y="{ly}" width="{lw/n+1:.1f}" '
                   f'height="{lh}" fill="rgb({r},{g},{b})"/>')
    for frac, lab in ((0, f"{smin:.0f}"), (0.5, f"{(smin+smax)/2:.0f}"),
                      (1, f"{smax:.0f} dB")):
        svg.append(f'<text x="{lx+lw*frac:.0f}" y="{ly+lh+16}" '
                   f'text-anchor="middle" font-size="11">{lab}</text>')
    svg.append(f'<text x="{M}" y="{ly-4}" font-size="11">SINR  '
               f'(white dots = base stations, ISD-grid)</text>')
    svg.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(svg))


def cdf_svg(scn, centre_sinr, path):
    W, H = 640, 440
    L, R, T, B = 64, 30, 46, 56
    pw, ph = W - L - R, H - T - B
    smin, smax = -15.0, 35.0
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'font-family="Segoe UI, Arial, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           f'<text x="{W/2}" y="26" text-anchor="middle" font-size="15" '
           f'font-weight="bold">Centre-cell SINR CDF - {scn.name[:42]}</text>',
           f'<line x1="{L}" y1="{T}" x2="{L}" y2="{T+ph}" stroke="#444"/>',
           f'<line x1="{L}" y1="{T+ph}" x2="{L+pw}" y2="{T+ph}" stroke="#444"/>']

    def sx(v):
        return L + pw * (v - smin) / (smax - smin)

    def sy(p):
        return T + ph * (1 - p)

    for p in (0, 0.25, 0.5, 0.75, 1.0):
        y = sy(p)
        svg.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L+pw}" y2="{y:.1f}" stroke="#eee"/>')
        svg.append(f'<text x="{L-8}" y="{y+4:.1f}" text-anchor="end" font-size="11">'
                   f'{p*100:.0f}%</text>')
    for v in range(int(smin), int(smax) + 1, 10):
        x = sx(v)
        svg.append(f'<line x1="{x:.1f}" y1="{T+ph}" x2="{x:.1f}" y2="{T+ph+5}" stroke="#444"/>')
        svg.append(f'<text x="{x:.1f}" y="{T+ph+20}" text-anchor="middle" font-size="11">{v}</text>')
    svg.append(f'<text x="{L+pw/2}" y="{H-12}" text-anchor="middle" font-size="12">SINR (dB)</text>')
    n = len(centre_sinr)
    pts = " ".join(f"{sx(v):.1f},{sy((i+1)/n):.1f}" for i, v in enumerate(centre_sinr))
    svg.append(f'<polyline points="{pts}" fill="none" stroke="#1f6feb" stroke-width="2.4"/>')
    svg.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(svg))


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="6G system-level multi-cell sim")
    ap.add_argument("--band", choices=list(BANDS), default="upper6GHz")
    ap.add_argument("--service", choices=["mobile", "fwa", "fwa_long"], default="mobile")
    ap.add_argument("--isd", type=float, default=500.0, help="inter-site distance (m)")
    ap.add_argument("--rain", type=float, default=0.0)
    ap.add_argument("--grid", type=int, default=121, help="heatmap resolution")
    ap.add_argument("--bf-isolation", type=float, default=12.0,
                    help="dB the neighbour beams are down toward a given user "
                         "(0=reuse-1 pessimistic, 21=element-gain optimistic)")
    args = ap.parse_args()

    scn = next(s for s in build_scenarios(args.service)
               if s.fc_ghz == BANDS[args.band]["fc_ghz"])
    scn.rain_rate_mmph = args.rain

    sites, heat, centre_sinr, span = simulate(
        scn, args.isd, grid=args.grid, bf_isolation_db=args.bf_isolation)
    st = stats(scn, centre_sinr)

    print(f"\n=== System-level: {scn.name} ===")
    print(f"ISD={args.isd:.0f} m   sites={len(sites)} (2 rings)   "
          f"users in centre cell={st['users_in_centre_cell']}   "
          f"bf_isolation={args.bf_isolation:.0f} dB")
    print(f"Coverage (SINR>={scn.required_sinr_db:.0f} dB): {st['coverage_pct']:.1f}%")
    print(f"SINR  p5={st['sinr_p5_db']:.1f}  p50={st['sinr_p50_db']:.1f}  "
          f"p95={st['sinr_p95_db']:.1f} dB")
    print(f"Per-user rate  cell-edge(5%)={st['rate_edge_mbps']:.0f} Mbps  "
          f"median={st['rate_median_mbps']:.0f} Mbps")

    os.makedirs(OUT_DIR, exist_ok=True)
    tag = f"{args.band}_{args.service}_isd{int(args.isd)}"
    heatmap_svg(scn, sites, heat, span, os.path.join(OUT_DIR, f"sinrmap_{tag}.svg"), args.grid)
    cdf_svg(scn, centre_sinr, os.path.join(OUT_DIR, f"sinrcdf_{tag}.svg"))
    print(f"Wrote SINR heatmap + CDF to: {OUT_DIR}")
    print(f"Interferers at array_gain - {args.bf_isolation:.0f} dB "
          f"(bf_isolation knob); median SINR, no shadow fading. "
          f"Calibrate bf_isolation to trial data.")


if __name__ == "__main__":
    main()
