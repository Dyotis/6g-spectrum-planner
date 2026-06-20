"""
One-click PDF report for the 6G spectrum band assessment.

Bundles the band comparison, coverage and MU-MIMO results, the configuration,
the standards references and the honesty caveats into a single PDF suitable as a
Liaison-Statement data pack. Charts are drawn natively (no SVG-import fidelity
risk); tables carry the exact numbers.

Native PDF via fpdf2 (pure Python, no system libraries).

CLI:  python report.py            -> output/6g_spectrum_report.pdf
GUI:  the Report tab calls build_report_bytes() for a download button.
"""

import os

from fpdf import FPDF

from bands import BANDS, build_scenarios
from radio import evaluate
from syslevel import simulate, stats, _color
from mu_mimo import sweep, summarise, pc_ceiling_db

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
BLUE = (31, 111, 235)
DARK = (33, 41, 54)


# ----------------------------------------------------------------- compute
def _scn(band, service, ov):
    scn = next(s for s in build_scenarios(service)
               if s.fc_ghz == BANDS[band]["fc_ghz"])
    for k, v in ov:
        if v is not None and hasattr(scn, k):
            setattr(scn, k, v)
    return scn


def _gather(service, isd, bf_iso, mu_eff, rain, area, kmax, ov, pilot_reuse=0):
    """Run every analysis for all three bands. Returns a dict of lists."""
    bands, cover, mu = [], [], []
    pc = pc_ceiling_db(pilot_reuse)
    map_key = "upper6GHz" if "upper6GHz" in BANDS else next(iter(BANDS))
    mp = None
    for key in BANDS:
        scn = _scn(key, service, ov)
        bands.append(evaluate(scn, deploy_area_km2=area))
        sites, heat, centre, span = simulate(scn, isd, grid=61, bf_isolation_db=bf_iso)
        if key == map_key:
            mp = {"sites": sites, "heat": heat, "span": span, "name": scn.name}
        st = stats(scn, centre)
        st["band"] = BANDS[key]["label"]
        cover.append(st)
        rows = sweep(scn, centre, kmax, mu_eff, pc)
        su, best, gain, per_user = summarise(scn, rows)
        mu.append({"band": BANDS[key]["label"], "M": scn.n_elements,
                   "su_gbps": su["cell_tput_mbps"] / 1000,
                   "mu_gbps": best["cell_tput_mbps"] / 1000,
                   "best_k": best["k"], "gain": gain, "per_user": per_user})
    return {"bands": bands, "cover": cover, "mu": mu, "map": mp}


# -------------------------------------------------------------------- PDF
class Report(FPDF):
    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "", 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 6, "6G Spectrum Band Assessment", align="L")
        self.cell(0, 6, "model estimates - not a field trial", align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "I", 7)
        self.set_text_color(120, 120, 120)
        self.cell(0, 6, f"Built by Dyotis Technologies (www.dyotis.com)  |  "
                  f"TR 38.901 + ITU-R + Shannon  |  page {self.page_no()}", align="C")
        self.set_text_color(0, 0, 0)

    def h2(self, text):
        self.ln(2)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*DARK)
        self.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.set_draw_color(*BLUE)
        self.set_line_width(0.5)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)

    def body(self, text):
        self.set_font("Helvetica", "", 10)
        self.multi_cell(0, 5, text)
        self.ln(1)


def _vbars(pdf, x, y, w, h, labels, values, title, unit, color=BLUE):
    pdf.set_xy(x, y - 7)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(w, 5, title)
    base = y + h
    pdf.set_draw_color(120, 120, 120)
    pdf.set_line_width(0.2)
    pdf.line(x, y, x, base)
    pdf.line(x, base, x + w, base)
    vmax = (max(values) * 1.25) if values and max(values) > 0 else 1.0
    n = max(1, len(values))
    slot = w / n
    bw = slot * 0.5
    for i, (lab, val) in enumerate(zip(labels, values)):
        bh = (val / vmax) * h
        bx = x + slot * i + (slot - bw) / 2
        pdf.set_fill_color(*color)
        pdf.rect(bx, base - bh, bw, bh, style="F")
        pdf.set_xy(x + slot * i, base - bh - 4)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(slot, 4, f"{val:.2f}" if val < 10 else f"{val:.0f}", align="C")
        pdf.set_xy(x + slot * i, base + 1)
        pdf.set_font("Helvetica", "", 7)
        pdf.multi_cell(slot, 3, lab, align="C")
    pdf.set_xy(x, base + 9)
    pdf.set_font("Helvetica", "I", 7)
    pdf.cell(w, 3, unit)


def _table(pdf, headers, rows, widths):
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_fill_color(*BLUE)
    pdf.set_text_color(255, 255, 255)
    for hh, ww in zip(headers, widths):
        pdf.cell(ww, 6, hh, border=0, align="C", fill=True)
    pdf.ln()
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 8)
    fill = False
    for r in rows:
        pdf.set_fill_color(238, 242, 248)
        for cell, ww in zip(r, widths):
            pdf.cell(ww, 5.5, str(cell), border=0, align="C", fill=fill)
        pdf.ln()
        fill = not fill


def _heatmap(pdf, x, y, size, heat, span, sites, title):
    """Draw a native SINR heatmap (grid of coloured cells) at (x,y), side=size mm."""
    grid = max(1, int(round(len(heat) ** 0.5)))
    cell = size / grid
    smin, smax = -10.0, 30.0

    def sx(ux):
        return x + size * (ux + span) / (2 * span)

    def sy(uy):
        return y + size * (1 - (uy + span) / (2 * span))

    pdf.set_font("Helvetica", "B", 10)
    pdf.set_xy(x, y - 6)
    pdf.cell(size, 5, title)
    for (ux, uy, sinr, _s) in heat:
        r, g, b = _color((sinr - smin) / (smax - smin))
        pdf.set_fill_color(r, g, b)
        pdf.rect(sx(ux) - cell / 2, sy(uy) - cell / 2, cell + 0.25, cell + 0.25, style="F")
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.2)
    for (sxx, syy) in sites:
        pdf.set_fill_color(255, 255, 255)
        pdf.ellipse(sx(sxx) - 0.9, sy(syy) - 0.9, 1.8, 1.8, style="FD")
    pdf.rect(x, y, size, size)


def _colorbar(pdf, x, y, w, smin=-10, smax=30):
    n = 50
    for i in range(n):
        r, g, b = _color(i / (n - 1))
        pdf.set_fill_color(r, g, b)
        pdf.rect(x + w * i / n, y, w / n + 0.3, 4, style="F")
    pdf.set_font("Helvetica", "", 7)
    for frac, lab in ((0.0, f"{smin:.0f}"), (0.5, f"{(smin + smax) / 2:.0f}"),
                      (1.0, f"{smax:.0f} dB")):
        pdf.set_xy(x + w * frac - 6, y + 4.5)
        pdf.cell(12, 3, lab, align="C")


def build_report_bytes(service="mobile", isd=500, bf_iso=12, mu_eff=0.75, rain=0,
                       area=1000, kmax=16, tx_power=49, elem_gain=6, ue_gain=None,
                       penetration=None, pilot_reuse=0, date_str="(date not set)"):
    ov = (("bs_tx_power_dbm", float(tx_power)), ("element_gain_dbi", float(elem_gain)),
          ("rain_rate_mmph", float(rain)))
    if ue_gain is not None:
        ov += (("ue_gain_dbi", float(ue_gain)),)
    if penetration is not None:
        ov += (("penetration_db", float(penetration)),)
    d = _gather(service, isd, bf_iso, mu_eff, rain, area, kmax, ov, pilot_reuse)

    longest = max(d["bands"], key=lambda r: r["cell_range_m"])
    fastest = max(d["bands"], key=lambda r: r["rate_peak_mbps"])
    best_cap = max(d["mu"], key=lambda r: r["mu_gbps"])

    pdf = Report()
    pdf.set_auto_page_break(True, margin=16)
    pdf.add_page()

    # title block
    pdf.set_fill_color(*BLUE)
    pdf.rect(0, 0, pdf.w, 26, style="F")
    pdf.set_xy(pdf.l_margin, 7)
    pdf.set_font("Helvetica", "B", 17)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 8, "6G Spectrum Band Assessment")
    pdf.set_xy(pdf.l_margin, 16)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 6, "Candidate 6G spectrum bands  |  first-order coverage & capacity assessment")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(18)

    pc = pc_ceiling_db(pilot_reuse)
    pc_txt = f"{pc:.1f} dB (reuse {pilot_reuse:g})" if pc is not None else "off"
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(90, 90, 90)
    pdf.multi_cell(0, 5, f"Generated: {date_str}    Service: {service}    ISD: {isd} m    "
                   f"bf_isolation: {bf_iso} dB    mu_eff: {mu_eff}    "
                   f"pilot-contam: {pc_txt}    rain: {rain} mm/h")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(2)

    pdf.h2("Executive summary")
    pdf.body(
        f"- Longest reach: {longest['scenario'].split(' /')[0]} at "
        f"{longest['cell_range_m']/1000:.2f} km cell range.\n"
        f"- Highest per-user peak rate: {fastest['scenario'].split(' /')[0]} at "
        f"{fastest['rate_peak_mbps']/1000:.1f} Gbps.\n"
        f"- Highest cell capacity (MU-MIMO): {best_cap['band']} at "
        f"{best_cap['mu_gbps']:.2f} Gbps/cell ({best_cap['gain']:.1f}x over single-user).\n"
        f"- Limiting link for {service}: {d['bands'][0]['limiting_link']}.\n"
        f"- Read-out: treat ~600 MHz as the coverage layer and the 6-8 GHz "
        f"128T128R bands as the capacity layer.")

    pdf.h2("Band comparison")
    _table(pdf,
           ["Band", "fc GHz", "BW MHz", "ArrGain", "Range km", "EdgeMbps", "PeakMbps", "Sites/100km2"],
           [[r["scenario"].split(" /")[0], f"{r['fc_ghz']:.3f}", f"{r['bw_mhz']:.0f}",
             f"{r['bs_array_gain_dbi']:.0f}", f"{r['cell_range_m']/1000:.2f}",
             f"{r['rate_edge_mbps']:.0f}", f"{r['rate_peak_mbps']:.0f}",
             f"{r['sites_per_100km2']:.1f}"] for r in d["bands"]],
           [40, 16, 16, 18, 20, 20, 20, 26])
    pdf.ln(4)

    # charts
    y0 = pdf.get_y() + 6
    _vbars(pdf, pdf.l_margin, y0, 80, 34,
           [r["scenario"].split(" /")[0].split(" ")[0] for r in d["bands"]],
           [r["cell_range_m"] / 1000 for r in d["bands"]],
           "Cell range by band", "km")
    _vbars(pdf, pdf.l_margin + 95, y0, 80, 34,
           [r["band"].split(" ")[0] for r in d["mu"]],
           [r["mu_gbps"] for r in d["mu"]],
           "MU-MIMO cell capacity", "Gbps/cell", color=(45, 164, 78))
    pdf.set_y(y0 + 48)

    pdf.h2("Coverage (system-level, multi-cell)")
    _table(pdf,
           ["Band", "Coverage %", "Median SINR", "Edge SINR", "Edge Mbps"],
           [[c["band"].split(" ")[0], f"{c['coverage_pct']:.1f}", f"{c['sinr_p50_db']:.1f}",
             f"{c['sinr_p5_db']:.1f}", f"{c['rate_edge_mbps']:.0f}"] for c in d["cover"]],
           [44, 28, 30, 28, 28])
    pdf.ln(4)

    pdf.h2("MU-MIMO cell capacity")
    _table(pdf,
           ["Band", "Antennas M", "SU Gbps", "MU Gbps", "Best K", "Mbps/user", "MU gain"],
           [[m["band"].split(" ")[0], str(m["M"]), f"{m['su_gbps']:.2f}", f"{m['mu_gbps']:.2f}",
             str(m["best_k"]), f"{m['per_user']:.0f}", f"{m['gain']:.1f}x"] for m in d["mu"]],
           [40, 24, 22, 22, 20, 24, 22])
    pdf.ln(4)

    mp = d.get("map")
    if mp:
        pdf.add_page()
        pdf.h2("Coverage map - downlink SINR (representative band)")
        yy = pdf.get_y() + 6
        _heatmap(pdf, pdf.l_margin, yy, 115, mp["heat"], mp["span"], mp["sites"],
                 mp["name"][:52])
        _colorbar(pdf, pdf.l_margin, yy + 115 + 5, 115)
        pdf.set_xy(pdf.l_margin, yy + 115 + 16)
        pdf.set_font("Helvetica", "I", 8)
        pdf.multi_cell(0, 4, f"19-site hex network, ISD={isd} m, bf_isolation={bf_iso} dB. "
                       "White dots = base stations. Median downlink SINR, no shadow "
                       "fading. Colour bar in dB.")
        pdf.ln(2)

    pdf.h2("Assumptions, models and caveats")
    pdf.body(
        "Models: 3GPP TR 38.901 path loss (UMa/RMa, LOS/NLOS, valid 0.5-100 GHz); "
        "extended-range LOS (free-space + clutter margin) for long-range FWA, valid "
        "to the radio horizon (~30 km), NOT full ITU-R P.1812; ITU-R P.676 gaseous "
        "and P.838 rain attenuation; Shannon capacity capped at a 256-QAM ceiling; "
        "coherent array gain element + 10log10(N); zero-forcing MU-MIMO (power split "
        "1/K, array gain M -> M-K+1) with a pilot-contamination SINR ceiling.\n\n"
        "Calibration knobs (NOT physics constants - tune to trial measurements): "
        "bf_isolation sets how far neighbour beams are suppressed (0 = reuse-1 "
        "pessimistic, 21 = ideal); mu_eff lumps CSI/precoding/scheduling loss; "
        "pilot reuse sets the contamination ceiling (lower reuse = worse).\n\n"
        "Validity: 38.901 ranges are enforced (UMa 5 km, RMa 10 km), the ext-LOS "
        "model to ~30 km; ranges at the cap are flagged, not extrapolated. "
        "Deployment values (power, antenna heights, penetration, margins) are "
        "industry-typical defaults; set them to the actual trial equipment. All "
        "numbers are first-order estimates to compare bands and plan trials - not a "
        "substitute for field measurement.")

    return bytes(pdf.output())


def main():
    from datetime import date
    os.makedirs(OUT_DIR, exist_ok=True)
    data = build_report_bytes(pilot_reuse=3, date_str=date.today().isoformat())
    path = os.path.join(OUT_DIR, "6g_spectrum_report.pdf")
    with open(path, "wb") as f:
        f.write(data)
    print(f"Wrote {path} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
