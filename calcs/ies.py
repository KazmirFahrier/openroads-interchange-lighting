"""IES LM-63 photometric files (type C) and a vectorized intensity lookup for the point-by-point calculation."""
import bisect, math, pathlib

import numpy as np


class IES:
    """LM-63 photometric file, type C photometry (roadway luminaires)."""

    def __init__(self, path):
        text = pathlib.Path(path).read_text(errors="replace").splitlines()
        self.header = [l for l in text if l.startswith("[")]
        i = next(k for k, l in enumerate(text) if l.strip().upper().startswith("TILT"))
        if text[i].split("=", 1)[1].strip().upper() != "NONE":
            raise ValueError("TILT data in the file is not supported")
        nums = " ".join(text[i + 1:]).replace(",", " ").split()
        v = [float(x) for x in nums]
        n_lamps, lm_lamp, mult, n_v, n_h, ptype, units, w, l_, h = v[:10]
        if int(ptype) != 1:
            raise ValueError("only type C photometry is supported")
        ballast, _future, self.watts = v[10:13]
        k = 13
        n_v, n_h = int(n_v), int(n_h)
        self.v = v[k:k + n_v]; k += n_v
        self.h = v[k:k + n_h]; k += n_h
        cd = v[k:k + n_v * n_h]
        if len(cd) != n_v * n_h:
            raise ValueError("candela table is short")
        scale = mult * ballast
        self.cd = [[c * scale for c in cd[j * n_v:(j + 1) * n_v]] for j in range(n_h)]
        self.lumens_lamp = lm_lamp
        # Absolute photometry (LED) gives -1 lamp lumens; compute the flux from the candela table.
        self.lumens = self._flux()

    def _flux(self):
        """Zonal lumens: integrate I over the sphere using the vertical and horizontal grid."""
        hs = self._full_h()
        tot = 0.0
        for a in range(len(self.v) - 1):
            g0, g1 = math.radians(self.v[a]), math.radians(self.v[a + 1])
            band = math.cos(g0) - math.cos(g1)
            for b in range(len(hs) - 1):
                dc = math.radians(hs[b + 1] - hs[b])
                i = (self.intensity(hs[b], self.v[a]) + self.intensity(hs[b], self.v[a + 1])
                     + self.intensity(hs[b + 1], self.v[a]) + self.intensity(hs[b + 1], self.v[a + 1])) / 4
                tot += i * band * dc
        return tot

    def _full_h(self):
        return [x * 5.0 for x in range(73)]

    def _h_index(self, c):
        """Map a horizontal angle onto the file's angles using its symmetry."""
        last = self.h[-1]
        c %= 360.0
        if len(self.h) == 1:
            return 0.0
        if last == 90.0:       # quadrant symmetry
            c = c if c <= 90 else 180 - c if c <= 180 else c - 180 if c <= 270 else 360 - c
        elif last == 180.0:    # bilateral symmetry about the 0-180 plane
            c = c if c <= 180 else 360 - c
        return c

    def intensity(self, c, g):
        c = self._h_index(c)
        if g > self.v[-1] or g < self.v[0]:
            return 0.0
        rows = self.cd

        def vert(row):
            j = bisect.bisect_right(self.v, g) - 1
            j = min(max(j, 0), len(self.v) - 2)
            t = (g - self.v[j]) / (self.v[j + 1] - self.v[j])
            return row[j] * (1 - t) + row[j + 1] * t

        if len(self.h) == 1:
            return vert(rows[0])
        k = bisect.bisect_right(self.h, c) - 1
        k = min(max(k, 0), len(self.h) - 2)
        t = (c - self.h[k]) / (self.h[k + 1] - self.h[k])
        return vert(rows[k]) * (1 - t) + vert(rows[k + 1]) * t



def table(ies, step=0.5):
    """Intensity (cd) on a regular grid: C = 0..360 by `step`, gamma = 0..180 by `step`."""
    cs = np.arange(0, 360 + step / 2, step)
    gs = np.arange(0, 180 + step / 2, step)
    t = np.array([[ies.intensity(c, g) for g in gs] for c in cs])
    return t, step


def lookup(tab, c_deg, g_deg):
    """Bilinear intensity from table() at arrays of C and gamma (degrees)."""
    t, step = tab
    c = np.mod(c_deg, 360.0) / step
    g = np.clip(g_deg, 0, 180) / step
    i0 = np.clip(np.floor(c).astype(int), 0, t.shape[0] - 2)
    j0 = np.clip(np.floor(g).astype(int), 0, t.shape[1] - 2)
    a, b = c - i0, g - j0
    return (t[i0, j0] * (1 - a) * (1 - b) + t[i0 + 1, j0] * a * (1 - b)
            + t[i0, j0 + 1] * (1 - a) * b + t[i0 + 1, j0 + 1] * a * b)
