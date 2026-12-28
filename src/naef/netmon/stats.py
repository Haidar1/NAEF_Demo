def percentile(vals, q):
    """Linear-interpolation percentile (same convention as numpy default). q in 0..100."""
    s = sorted(v for v in vals if v is not None)
    if not s:
        raise ValueError("percentile of empty data")
    k = (len(s) - 1) * q / 100.0
    f = int(k); c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)

def median(vals):
    return percentile(vals, 50)
