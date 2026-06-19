"""
Self-checks for the propagation/link-budget code. No external deps.

Validates the TR 38.901 implementation against physics anchors so the numbers
in the Liaison Statement can be defended:
  1. UMa LOS near-in should track free-space path loss (FSPL) within ~1 dB.
  2. Path loss must be monotone increasing with distance.
  3. NLOS >= LOS at every distance.
  4. Higher frequency => higher path loss (same geometry).
  5. 128-element array gain ~= single element + 21 dB.
"""

import math
from propagation import TR38901
from radio import array_gain_dbi


def fspl_db(d_m, fc_ghz):
    # 20log10(d_km) + 20log10(f_MHz) + 32.44778
    return (20 * math.log10(d_m / 1000.0) + 20 * math.log10(fc_ghz * 1000.0)
            + 32.44778)


def check(name, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    return cond


def main():
    ok = True

    # 1. UMa LOS ~ FSPL near-in (100 m), several bands
    for fc in (0.66, 6.775, 7.75):
        pl = TR38901.uma_los(100.0, fc)
        fs = fspl_db(100.0, fc)
        ok &= check(f"UMa LOS vs FSPL @100m {fc} GHz "
                    f"(PL={pl:.1f} FSPL={fs:.1f})", abs(pl - fs) < 1.5)

    # 2. monotonic in distance
    prev = -1e9
    mono = True
    for d in range(20, 5000, 50):
        v = TR38901.uma_nlos(d, 6.775)
        mono &= v >= prev
        prev = v
    ok &= check("UMa NLOS monotone increasing with distance", mono)

    # 3. NLOS >= LOS
    nlos_ge = all(TR38901.uma_nlos(d, 6.775) >= TR38901.uma_los(d, 6.775)
                  for d in range(50, 5000, 100))
    ok &= check("UMa NLOS >= LOS at all distances", nlos_ge)

    # 4. higher freq => higher loss
    hf = TR38901.uma_nlos(500, 7.75) > TR38901.uma_nlos(500, 0.66)
    ok &= check("Higher frequency => higher path loss", hf)

    # 5. array gain
    g = array_gain_dbi(128, 6.0)
    ok &= check(f"128-elem array gain ~ +21 dB (={g:.1f} dBi)",
                abs(g - (6.0 + 21.07)) < 0.3)

    print("\nALL PASS" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
