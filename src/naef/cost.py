"""Operational cost per 1,000 inferences: 1000 * (C_cloud + C_data) / N (proposal 3.1.5).
All prices are PLACEHOLDERS (provenance demo) until you enter real quotes and the FX rate."""
from dataclasses import dataclass, asdict, replace

@dataclass
class Pricing:
    instance_usd_h: float = 0.17
    data_usd_gb: float = 0.09
    fx_ngn_per_usd: float = 1500.0
    tariff_grid_ngn_kwh: float = 210.0
    tariff_gen_ngn_kwh: float = 900.0
    provenance: str = "demo"
    def to_dict(self): return asdict(self)

def cost_per_1000(wall_s, bytes_total, n, p: Pricing):
    c_cloud = wall_s / 3600.0 * p.instance_usd_h
    c_data = bytes_total / 1e9 * p.data_usd_gb
    usd = 1000.0 * (c_cloud + c_data) / n
    return {"usd": usd, "ngn": usd * p.fx_ngn_per_usd, "cloud_usd": 1000 * c_cloud / n, "data_usd": 1000 * c_data / n}

def electricity_ngn_per_1000(e_j_per_inf, tariff_ngn_kwh):
    return e_j_per_inf * 1000 / 3.6e6 * tariff_ngn_kwh

def sensitivity_grid(base: Pricing):
    """Scenarios from proposal 3.1.7: instance price, data price, FX, electricity source."""
    out = {"base": base}
    for k, f in (("instance_x0.5", .5), ("instance_x2", 2.0)):
        out[k] = replace(base, instance_usd_h=base.instance_usd_h * f)
    for k, f in (("data_x0.5", .5), ("data_x2", 2.0)):
        out[k] = replace(base, data_usd_gb=base.data_usd_gb * f)
    for k, f in (("fx_x0.7", .7), ("fx_x1.3", 1.3)):
        out[k] = replace(base, fx_ngn_per_usd=base.fx_ngn_per_usd * f)
    return out
