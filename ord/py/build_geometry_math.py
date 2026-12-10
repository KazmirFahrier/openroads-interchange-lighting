"""Profile elevation from VPIs and symmetric parabolic curve lengths (US survey feet)."""


def prof(v, vc, s):
    z = None
    for j in range(len(v) - 1):
        if v[j][0] <= s <= v[j + 1][0]:
            z = v[j][1] + (v[j + 1][1] - v[j][1]) * (s - v[j][0]) / (v[j + 1][0] - v[j][0])
    for j in range(1, len(v) - 1):
        L = vc[j - 1]
        if L > 0 and v[j][0] - L / 2 <= s <= v[j][0] + L / 2:
            g0 = (v[j][1] - v[j - 1][1]) / (v[j][0] - v[j - 1][0])
            g1 = (v[j + 1][1] - v[j][1]) / (v[j + 1][0] - v[j][0])
            x = s - (v[j][0] - L / 2)
            z = v[j][1] - g0 * L / 2 + g0 * x + (g1 - g0) / (2 * L) * x * x
    return z
