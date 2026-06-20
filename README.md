# 6G Spectrum Band Planner

An interactive, standards-based tool for comparing candidate **6G spectrum bands**
on coverage, capacity and massive-MIMO performance — built on published 3GPP and
ITU-R models, with every assumption exposed and tunable.

> **What this is:** a transparent, first-order **planning and teaching** tool that
> turns the textbook 5G/6G radio models into numbers and charts you can explore.
>
> **What this is *not*:** a calibrated, measurement-validated simulator. It is not
> a replacement for ns-3, MATLAB 5G Toolbox, NVIDIA Sionna or commercial planning
> suites (Atoll, iBwave). The absolute numbers depend on two clearly-labelled
> calibration knobs and should be fitted to real measurements before being quoted.
> Use it to **compare bands, build intuition, and plan where to measure** — not as
> a source of authoritative deployment figures.

Motivated by the global debate over 6G "upper mid-band" (FR3) spectrum — including
the bands under study at WRC-23/WRC-27.

---

## ▶ Live demo

**→ [6g-spectrum-planner.streamlit.app](https://6g-spectrum-planner.streamlit.app/)**

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://6g-spectrum-planner.streamlit.app/)

*(tip: add a screenshot or GIF here — `docs/screenshot.png`)*

---

## Why

6G needs new spectrum, and the leading candidate is the **upper mid-band (7–24 GHz,
"FR3")** — enough bandwidth for capacity, but worse propagation than today's
mid-band, only closed by very large antenna arrays. This tool lets you *see* that
trade-off for the bands actually being studied:

| Band | Centre | BW | Role | Status |
|------|--------|----|------|--------|
| ~600 MHz (low band) | 0.66 GHz | 20 MHz | coverage layer | deployed worldwide |
| 6425–7125 MHz | 6.775 GHz | 100 MHz | mid-band capacity | IMT-identified at **WRC-23** |
| 7.1–8.4 GHz | 7.75 GHz | 100 MHz | upper mid-band | under study, **WRC-27 AI 1.7** |

Massive MIMO: 128T128R is modelled at 6–8 GHz (a small panel is feasible there);
~600 MHz uses 8T8R, because its ~0.45 m wavelength makes a 128-element panel
impractical.

## Features

- **Band comparison** — path loss, link budget, EIRP, uplink/downlink MAPL, cell
  range, capacity (Mbps) and site density, side by side.
- **System-level coverage** — drop a 19-site hex network, compute per-user SINR
  with real inter-cell interference, render an interactive **SINR heatmap + CDF**.
- **MU-MIMO cell capacity** — zero-forcing massive-MIMO model showing the
  capacity-vs-streams trade-off and the multi-user gain over single-user MIMO,
  including a tunable **pilot-contamination** SINR ceiling.
- **Long-range FWA** — an extended LOS model (free-space + clutter, valid to the
  radio horizon) so fixed-wireless bands can be compared past the 10 km RMa cap.
- **Interactive GUI** (Streamlit) — sliders for every parameter, live charts, KPI
  tiles, and a one-click **PDF report** (with an embedded SINR heatmap).
- **Self-tests** — the propagation code is checked against free-space path loss
  (matches within 0.2 dB) and the multi-cell SINR against textbook distributions.

## The science (and its honest limits)

Every formula traces to a published source — nothing is invented:

| Component | Model | Reference |
|-----------|-------|-----------|
| Path loss (UMa/RMa, LOS/NLOS) | exact formulas, 0.5–100 GHz | **3GPP TR 38.901** |
| Extended LOS (long-range FWA) | free-space + clutter margin, to horizon | **ITU-R P.525** (simplified) |
| Rain attenuation | γ = k·R^α | **ITU-R P.838** |
| Gaseous attenuation | simplified (negligible < 10 GHz) | **ITU-R P.676** |
| Capacity | log₂(1+SINR), capped at a 256-QAM ceiling | **Shannon–Hartley** |
| Array / beamforming gain | element + 10·log₁₀(N) | array theory |
| MU-MIMO + pilot contamination | ZF power split 1/K, gain M→M−K+1, SINR ceiling | massive-MIMO theory (Marzetta) |
| Noise floor | −174 dBm/Hz + 10·log₁₀(BW) + NF | Johnson–Nyquist |

**Honest caveats (please read before quoting any number):**
- It is a **first-order analytical model**, not link-level or ray-traced.
- It is validated against **other models**, not field measurements — i.e.
  internally consistent, not proven against reality.
- Distance validity is **enforced and flagged** (UMa 5 km, RMa 10 km, ext-LOS
  ~30 km horizon); ranges at the cap are flagged, never silently extrapolated.
  The ext-LOS model is a free-space + clutter approximation, **not** full
  ITU-R P.1812 (no terrain/diffraction engine).
- Two parameters dominate the results and are **calibration knobs, not physics
  constants** — see below.

### Calibration knobs

| Knob | Meaning | Default |
|------|---------|---------|
| `bf_isolation` | how far neighbour beams are suppressed (0 dB = full reuse-1 / pessimistic, 21 dB = ideal element-gain bound) | 12 dB |
| `mu_eff` | MU-MIMO efficiency lumping CSI / precoding / scheduling loss | 0.75 |
| `pilot_reuse` | pilot reuse factor setting the contamination SINR ceiling (0 = off, higher = cleaner) | 3 |
| `clutter_db` | obstruction margin in the long-range FWA ext-LOS model | 12 dB |

Calibrate these against measurements before using the absolute numbers. Until
then, treat outputs as **relative band comparisons**, which are far more robust
than the absolute values.

## Quick start (local)

```bash
git clone https://github.com/<you>/6g-spectrum-planner.git
cd 6g-spectrum-planner
python -m pip install -r requirements.txt
streamlit run app.py            # opens the GUI in your browser
```

Command-line, no install needed for the core (pure standard library):

```bash
python trial_planner.py --area 1000               # band comparison table + charts
python trial_planner.py --service fwa_long        # long-range FWA (extended LOS)
python syslevel.py --band upper6GHz --isd 500     # multi-cell SINR map + CDF
python mu_mimo.py  --band upper6GHz --pilot-reuse 3 --compare   # MU-MIMO + pilot contamination
python report.py                                  # -> output/6g_spectrum_report.pdf
python selftest.py                                # validate the physics
```

## Deploy to Streamlit Community Cloud (free)

1. Push this repo to a **public GitHub repository**.
2. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
3. **New app** → pick the repo, branch `main`, main file path `app.py`.
4. Deploy. `requirements.txt` is detected automatically; you get a public URL.

Notes: the free tier has ~1 GB RAM — this app is light and fits comfortably. Keep
the map resolution at 61 (default) for snappy interaction; 81 is heavier.

## Project structure

```
propagation.py   TR 38.901 path loss + ITU-R P.676/P.838 attenuation
radio.py         link budget, array gain, MAPL, coverage solver, capacity
bands.py         candidate bands + mobile/FWA deployment presets
trial_planner.py CLI: band comparison (tables, CSV, SVG charts)
syslevel.py      CLI: system-level multi-cell SINR + heatmaps
mu_mimo.py       CLI: MU-MIMO cell-capacity model
app.py           Streamlit GUI (imports the modules above — no physics in the UI)
report.py        one-click PDF report (fpdf2)
selftest.py      physics anchors (FSPL, monotonicity, NLOS ≥ LOS)
```

Dependencies: the **core CLI is pure standard library**. The GUI needs
`streamlit` (+pandas/altair); the PDF needs `fpdf2`. All in `requirements.txt`.

## Changelog

**v1.1** — long-range FWA (extended-LOS model, `--service fwa_long`),
MU-MIMO pilot-contamination ceiling (`pilot_reuse`), and an embedded SINR
heatmap in the PDF report. All three were the v1.0 roadmap items.

## Roadmap

- Optional ML spectrum-occupancy predictor (cognitive-radio brain).
- Full ITU-R P.1812 terrain/diffraction engine for FWA (the current ext-LOS
  model is a free-space + clutter approximation).
- Pilot contamination derived from the actual reuse geometry (currently a
  tunable ceiling from the reuse factor).

## Contributing

Issues and PRs welcome — especially **measured data** to calibrate `bf_isolation`
and `mu_eff`, or additional propagation models. Run `python selftest.py` before
submitting.

## Disclaimer

This software is provided for **education, exploration and first-order planning**.
It produces model estimates, not measurements, and must not be relied upon for
regulatory, safety, financial or final engineering decisions. Validate against
field trials before acting on any output. Not affiliated with or endorsed by 3GPP,
the ITU, or any operator.

## License

MIT — see [LICENSE](LICENSE).

## References

- 3GPP TR 38.901, *Study on channel model for frequencies from 0.5 to 100 GHz*.
- ITU-R P.676, *Attenuation by atmospheric gases and related effects*.
- ITU-R P.838, *Specific attenuation model for rain for use in prediction methods*.
- C. E. Shannon (1948), *A Mathematical Theory of Communication*.
- T. L. Marzetta et al., *Fundamentals of Massive MIMO*.

---

<p align="center">
  Built by <strong><a href="https://www.dyotis.com">Dyotis Technologies</a></strong> · <a href="https://www.dyotis.com">www.dyotis.com</a>
</p>
