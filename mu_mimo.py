"""
MU-MIMO cell-capacity model for 6G spectrum bands.

The single-link/system-level tools serve one user at a time (SU-MIMO), capped at
~n_layers by a single device's channel rank. The point of 128T128R is MU-MIMO:
use the array to co-schedule many users on the same time-frequency resource and
multiply *cell* sum capacity.

Model (zero-forcing massive MIMO, first-order, citeable):
  Start from the system-level downlink SINR distribution across the cell (full
  array gain, real inter-cell interference). For K co-scheduled spatial streams:
    - transmit power splits K ways            -> -10*log10(K) dB
    - ZF spends degrees of freedom nulling the other K-1 users, so per-stream
      array gain drops M -> (M-K+1)           -> +10*log10((M-K+1)/M) dB
    SINR_mu(K) = SINR_su + 10log10((M-K+1)/M) - 10log10(K)
  Cell sum SE(K) = mu_eff * K * mean_over_cell( min(log2(1+SINR_mu), SE_max) ).
  Residual CSI/precoding/scheduling loss folded into mu_eff (default 0.75; =1 at
  K=1). Inter-cell interference held at the system-level value (neighbours also
  do MU, so their *total* radiated interference is ~unchanged) - documented.

  Pilot contamination: cells reusing the same uplink pilots inject coherent
  interference that does NOT vanish as antennas grow, so per-stream SINR
  saturates at a ceiling (Marzetta). Modelled as a tunable ceiling from the
  pilot reuse factor (see pc_ceiling_db); SINR_mu is capped against it.

The SU baseline is the cell serving one user at its rank limit (n_layers streams).
MU gain = best cell capacity / SU-baseline cell capacity. This is exactly the
"MU unlocks more streams than one device's rank allows" story.

Pure standard library. Deterministic. SVG output.
"""

import argparse
import math
import os

from bands import build_scenarios, BANDS
from syslevel import simulate

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def mu_sinr_db(sinr_su_db, m, k):
    return sinr_su_db + 10.0 * math.log10((m - k + 1) / m) - 10.0 * math.log10(k)


def pc_ceiling_db(pilot_reuse):
    """
    Pilot-contamination SINR ceiling (dB) for a pilot reuse factor. Reuse 1 =
    every cell shares the same pilots (worst contamination); higher reuse =
    cleaner. Approx ceiling = 10 + 10*log10(reuse): the coherent interference
    from cells reusing a pilot does NOT vanish as antennas grow, so per-stream
    SINR saturates here (the real massive-MIMO limit, Marzetta). pilot_reuse<=0
    disables it. Calibrate to the deployed pilot plan / measurements.
    """
    if pilot_reuse is None or pilot_reuse <= 0:
        return None
    return 10.0 + 10.0 * math.log10(pilot_reuse)


def _apply_ceiling(sinr_db, ceiling_db):
    """Combine an SINR with a hard ceiling (parallel, linear) so SE saturates."""
    if ceiling_db is None:
        return sinr_db
    lin = 10.0 ** (sinr_db / 10.0)
    cap = 10.0 ** (ceiling_db / 10.0)
    return 10.0 * math.log10(1.0 / (1.0 / lin + 1.0 / cap))


def cell_sum(scn, sinr_dist, m, k, mu_eff, pc_ceiling=None):
    eff = 1.0 if k == 1 else mu_eff
    smu = [_apply_ceiling(mu_sinr_db(s, m, k), pc_ceiling) for s in sinr_dist]
    se_streams = [min(math.log2(1.0 + 10.0 ** (x / 10.0)), scn.se_max_per_layer)
                  for x in smu]
    mean_se = sum(se_streams) / len(se_streams)
    cell_se = eff * k * mean_se                       # bps/Hz summed over cell
    tput_mbps = cell_se * scn.bw_hz * (1.0 - scn.overhead) / 1e6
    smu_sorted = sorted(smu)
    median_smu = smu_sorted[len(smu_sorted) // 2]
    return {"k": k, "median_sinr_mu_db": median_smu, "mean_se_per_stream": mean_se,
            "cell_se": cell_se, "cell_tput_mbps": tput_mbps}


def sweep(scn, sinr_dist, kmax, mu_eff, pc_ceiling=None):
    m = scn.n_elements
    rows = []
    for k in range(1, min(kmax, m) + 1):
        rows.append(cell_sum(scn, sinr_dist, m, k, mu_eff, pc_ceiling))
    return rows


def summarise(scn, rows):
    su_k = max(1, scn.n_layers)                       # SU rank limit
    su_row = next((r for r in rows if r["k"] == su_k), rows[0])
    best = max(rows, key=lambda r: r["cell_tput_mbps"])
    gain = best["cell_tput_mbps"] / su_row["cell_tput_mbps"]
    per_user = best["cell_tput_mbps"] / best["k"]
    return su_row, best, gain, per_user


# ------------------------------------------------------------------- SVG
def capacity_svg(scn, rows, su_k, best_k, path):
    W, H = 720, 460
    L, R, T, B = 70, 30, 50, 56
    pw, ph = W - L - R, H - T - B
    ks = [r["k"] for r in rows]
    vals = [r["cell_tput_mbps"] / 1000.0 for r in rows]   # Gbps
    vmax = max(vals) * 1.15
    kmax = max(ks)

    def sx(k):
        return L + pw * (k - 1) / max(1, kmax - 1)

    def sy(v):
        return T + ph * (1 - v / vmax)

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'font-family="Segoe UI, Arial, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           f'<text x="{W/2}" y="26" text-anchor="middle" font-size="15" '
           f'font-weight="bold">MU-MIMO cell capacity vs co-scheduled streams - '
           f'{scn.name[:40]}</text>',
           f'<line x1="{L}" y1="{T}" x2="{L}" y2="{T+ph}" stroke="#444"/>',
           f'<line x1="{L}" y1="{T+ph}" x2="{L+pw}" y2="{T+ph}" stroke="#444"/>']
    for i in range(6):
        v = vmax * i / 5
        y = sy(v)
        svg.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L+pw}" y2="{y:.1f}" stroke="#eee"/>')
        svg.append(f'<text x="{L-8}" y="{y+4:.1f}" text-anchor="end" font-size="11">{v:.1f}</text>')
    svg.append(f'<text x="20" y="{T+ph/2}" font-size="12" '
               f'transform="rotate(-90 20 {T+ph/2})" text-anchor="middle">Cell capacity (Gbps)</text>')
    for r in rows:
        x = sx(r["k"])
        svg.append(f'<line x1="{x:.1f}" y1="{T+ph}" x2="{x:.1f}" y2="{T+ph+4}" stroke="#444"/>')
        if r["k"] == 1 or r["k"] % 2 == 0:
            svg.append(f'<text x="{x:.1f}" y="{T+ph+18}" text-anchor="middle" font-size="10">{r["k"]}</text>')
    svg.append(f'<text x="{L+pw/2}" y="{H-10}" text-anchor="middle" font-size="12">Co-scheduled streams K</text>')
    pts = " ".join(f"{sx(r['k']):.1f},{sy(r['cell_tput_mbps']/1000.0):.1f}" for r in rows)
    svg.append(f'<polyline points="{pts}" fill="none" stroke="#1f6feb" stroke-width="2.4"/>')
    for r in rows:
        svg.append(f'<circle cx="{sx(r["k"]):.1f}" cy="{sy(r["cell_tput_mbps"]/1000.0):.1f}" r="2.5" fill="#1f6feb"/>')
    # markers: SU rank limit and MU optimum
    for k, col, lab in ((su_k, "#cf222e", "SU limit"), (best_k, "#2da44e", "MU opt")):
        x = sx(k)
        svg.append(f'<line x1="{x:.1f}" y1="{T}" x2="{x:.1f}" y2="{T+ph}" '
                   f'stroke="{col}" stroke-dasharray="4 3" stroke-width="1.4"/>')
        svg.append(f'<text x="{x+4:.1f}" y="{T+14}" font-size="11" fill="{col}">{lab} (K={k})</text>')
    svg.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(svg))


# ------------------------------------------------------------------ main
def run_band(band, service, isd, bf_iso, grid, kmax, mu_eff, pilot_reuse=0):
    scn = next(s for s in build_scenarios(service)
               if s.fc_ghz == BANDS[band]["fc_ghz"])
    _sites, _heat, centre_sinr, _span = simulate(
        scn, isd, grid=grid, bf_isolation_db=bf_iso)
    rows = sweep(scn, centre_sinr, kmax, mu_eff, pc_ceiling_db(pilot_reuse))
    su_row, best, gain, per_user = summarise(scn, rows)
    return scn, rows, su_row, best, gain, per_user


def main():
    ap = argparse.ArgumentParser(description="MU-MIMO cell-capacity model")
    ap.add_argument("--band", choices=list(BANDS), default="upper6GHz")
    ap.add_argument("--service", choices=["mobile", "fwa", "fwa_long"], default="mobile")
    ap.add_argument("--isd", type=float, default=500.0)
    ap.add_argument("--bf-isolation", type=float, default=12.0)
    ap.add_argument("--grid", type=int, default=81)
    ap.add_argument("--kmax", type=int, default=16, help="max co-scheduled streams")
    ap.add_argument("--mu-eff", type=float, default=0.75, help="MU-MIMO efficiency (CSI/precoding/scheduling)")
    ap.add_argument("--pilot-reuse", type=float, default=3.0,
                    help="pilot reuse factor for contamination ceiling (0 = off)")
    ap.add_argument("--compare", action="store_true", help="tabulate all bands")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)

    scn, rows, su_row, best, gain, per_user = run_band(
        args.band, args.service, args.isd, args.bf_isolation, args.grid,
        args.kmax, args.mu_eff, args.pilot_reuse)

    pc = pc_ceiling_db(args.pilot_reuse)
    pc_txt = f"{pc:.1f} dB (reuse {args.pilot_reuse:g})" if pc is not None else "off"
    print(f"\n=== MU-MIMO: {scn.name}  (M={scn.n_elements}, ISD={args.isd:.0f} m, "
          f"bf_iso={args.bf_isolation:.0f} dB, mu_eff={args.mu_eff}, "
          f"pilot-contam ceiling={pc_txt}) ===")
    print(f"{'K':>3} {'medSINRmu(dB)':>14} {'SE/stream':>10} "
          f"{'cellSE(b/Hz)':>13} {'cellTput(Gbps)':>15}")
    for r in rows:
        print(f"{r['k']:>3} {r['median_sinr_mu_db']:>14.1f} "
              f"{r['mean_se_per_stream']:>10.2f} {r['cell_se']:>13.1f} "
              f"{r['cell_tput_mbps']/1000.0:>15.2f}")
    print(f"\nSU baseline (K={su_row['k']} = rank limit): "
          f"{su_row['cell_tput_mbps']/1000.0:.2f} Gbps/cell")
    at_cap = best['k'] == rows[-1]['k']
    label = "MU best within cap" if at_cap else "MU optimum"
    print(f"{label} (K={best['k']}): {best['cell_tput_mbps']/1000.0:.2f} Gbps/cell "
          f"-> {per_user:.0f} Mbps/user")
    print(f"MU-MIMO gain over SU: {gain:.1f}x")
    if at_cap:
        print(f"NOTE: capacity still rising at K={best['k']} (the --kmax cap). With "
              f"M={scn.n_elements} antennas the cell is MU-layer-limited, not "
              f"spatially limited - real gNBs cap DL layers ~16 for pilot/CSI/scheduler "
              f"reasons. More layers raise cell capacity but lower per-user rate.")

    capacity_svg(scn, rows, su_row['k'], best['k'],
                 os.path.join(OUT_DIR, f"mumimo_{args.band}_{args.service}.svg"))
    print(f"Wrote capacity curve to: {OUT_DIR}")

    if args.compare:
        print("\n--- Per-band MU-MIMO comparison (best K) ---")
        print(f"{'Band':>16} {'M':>4} {'bestK':>6} {'cellGbps':>9} {'Mbps/user':>10} {'MUgain':>7}")
        for b in BANDS:
            s, _r, su, bst, g, pu = run_band(
                b, args.service, args.isd, args.bf_isolation, args.grid,
                args.kmax, args.mu_eff, args.pilot_reuse)
            print(f"{BANDS[b]['label'][:16]:>16} {s.n_elements:>4} {bst['k']:>6} "
                  f"{bst['cell_tput_mbps']/1000.0:>9.2f} {bst['cell_tput_mbps']/bst['k']:>10.0f} "
                  f"{g:>6.1f}x")


if __name__ == "__main__":
    main()
