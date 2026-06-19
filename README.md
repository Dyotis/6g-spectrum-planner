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

`https://<your-app>.streamlit.app`  ← deploy in 2 minutes (see **Deploy** below)

*(add a screenshot or GIF here after first deploy — `docs/screenshot.png`)*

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
  capacity-vs-streams trade-off and the multi-user gain over single-user MIMO.
- **Interactive GUI** (Streamlit) — sliders for every parameter, live charts, KPI
  tiles, and a one-click **PDF report** export.
- **Self-tests** — the propagation code is checked against free-space path loss
  (matches within 0.2 dB) and the multi-cell SINR against textbook distributions.

## The science (and its honest limits)

Every formula traces to a published source — nothing is invented:

| Component | Model | Reference |
|-----------|-------|-----------|
| Path loss (UMa/RMa, LOS/NLOS) | exact formulas, 0.5–100 GHz | **3GPP TR 38.901** |
| Rain attenuation | γ = k·R^α | **ITU-R P.838** |
| Gaseous attenuation | simplified (negligible < 10 GHz) | **ITU-R P.676** |
| Capacity | log₂(1+SINR), capped at a 256-QAM ceiling | **Shannon–Hartley** |
| Array / beamforming gain | element + 10·log₁₀(N) | array theory |
| MU-MIMO | zero-forcing: power split 1/K, gain M→M−K+1 | massive-MIMO theory |
| Noise floor | −174 dBm/Hz + 10·log₁₀(BW) + NF | Johnson–Nyquist |

**Honest caveats (please read before quoting any number):**
- It is a **first-order analytical model**, not link-level or ray-traced.
- It is validated against **other models**, not field measurements — i.e.
  internally consistent, not proven against reality.
- TR 38.901 distance validity is **enforced and flagged** (UMa 5 km, RMa 10 km);
  longer-range FWA needs ITU-R P.1812/P.452 or measured data.
- Two parameters dominate the results and are **calibration knobs, not physics
  constants** — see below.

### Calibration knobs

| Knob | Meaning | Default |
|------|---------|---------|
| `bf_isolation` | how far neighbour beams are suppressed (0 dB = full reuse-1 / pessimistic, 21 dB = ideal element-gain bound) | 12 dB |
| `mu_eff` | MU-MIMO efficiency lumping CSI / precoding / scheduling loss | 0.75 |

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
python trial_planner.py --area 1000        # band comparison table + charts
python syslevel.py --band upper6GHz --isd 500   # multi-cell SINR map + CDF
python mu_mimo.py  --band upper6GHz --compare    # MU-MIMO cell capacity
python report.py                            # -> output/6g_spectrum_report.pdf
python selftest.py                          # validate the physics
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

## Roadmap

- Embed the SINR heatmap image into the PDF report.
- Longer-range FWA via ITU-R P.1812 (beyond TR 38.901's 10 km validity).
- MU-MIMO pilot contamination across cells.
- Optional ML spectrum-occupancy predictor.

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
