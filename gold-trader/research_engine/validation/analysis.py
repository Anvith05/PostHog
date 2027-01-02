#!/usr/bin/env python3
"""
validation/analysis.py — monthly / session / weekday / hourly breakdowns
(spec §4-6) computed on walk-forward OUT-OF-SAMPLE trades.

Disable flags follow a documented, sample-guarded rule (never one year alone):
a calendar month is flagged DISABLE-REVIEW only when it has >=12 trades across
>=2 years, aggregate PF < 0.8, and PF < 1.0 in every individual year.
"""
import pandas as pd

SESSIONS = [("ASIAN_00_08", 0, 8), ("LONDON_MORNING_08_12", 8, 12),
            ("OVERLAP_12_16", 12, 16), ("NY_AFTERNOON_16_21", 16, 21),
            ("LATE_21_24", 21, 24)]


def _agg(df):
    if df.empty:
        return {"n": 0, "wr": 0.0, "pf_r": 0.0, "exp_r": 0.0, "sum_r": 0.0}
    gw = df.loc[df.pnl_r > 0, "pnl_r"].sum()
    gl = -df.loc[df.pnl_r <= 0, "pnl_r"].sum()
    return {"n": int(len(df)), "wr": round(100 * (df.pnl_r > 0).mean(), 1),
            "pf_r": round(float(gw / gl), 2) if gl > 0 else 99.9,
            "exp_r": round(float(df.pnl_r.mean()), 3),
            "sum_r": round(float(df.pnl_r.sum()), 1)}


def with_dt(trades, family):
    df = pd.DataFrame(trades)
    if df.empty:
        return df
    df["family"] = family
    dt = pd.to_datetime(df["entry_ts"], unit="s", utc=True)
    df["dt"] = dt
    df["month"] = dt.dt.strftime("%Y-%m")
    df["cal_month"] = dt.dt.month
    df["year"] = dt.dt.year
    df["weekday"] = dt.dt.day_name().str[:3]
    df["hour_utc"] = dt.dt.hour
    df["hour_ny"] = dt.dt.tz_convert("America/New_York").dt.hour
    return df


def monthly_tables(all_df):
    rows, cal_rows = [], []
    if all_df.empty:
        return pd.DataFrame(rows), pd.DataFrame(cal_rows)
    for (fam, month), g in all_df.groupby(["family", "month"]):
        r = _agg(g)
        rows.append({"family": fam, "month": month, **r})
    for (fam, cm), g in all_df.groupby(["family", "cal_month"]):
        r = _agg(g)
        per_year = {int(y): _agg(gy) for y, gy in g.groupby("year")}
        flag = ""
        if r["n"] >= 12 and len(per_year) >= 2 and r["pf_r"] < 0.8 \
                and all(v["pf_r"] < 1.0 for v in per_year.values()):
            flag = "DISABLE_REVIEW"
        cal_rows.append({"family": fam, "cal_month": int(cm), **r,
                         "years": ",".join(f"{y}:{v['pf_r']}" for y, v in sorted(per_year.items())),
                         "flag": flag})
    return pd.DataFrame(rows), pd.DataFrame(cal_rows)


def session_table(all_df):
    rows = []
    if all_df.empty:
        return pd.DataFrame(rows)
    for fam, g in all_df.groupby("family"):
        for name, h0, h1 in SESSIONS:
            sub = g[(g.hour_utc >= h0) & (g.hour_utc < h1)]
            rows.append({"family": fam, "session": name, **_agg(sub)})
    return pd.DataFrame(rows)


def weekday_hourly_tables(all_df):
    wd_rows, hr_rows = [], []
    if all_df.empty:
        return pd.DataFrame(wd_rows), pd.DataFrame(hr_rows)
    order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for fam, g in all_df.groupby("family"):
        for wd in order:
            sub = g[g.weekday == wd]
            if len(sub):
                wd_rows.append({"family": fam, "weekday": wd, **_agg(sub)})
        for h in range(24):
            sub = g[g.hour_utc == h]
            r = _agg(sub)
            r["reliability"] = "OK" if r["n"] >= 10 else "THIN"
            hr_rows.append({"family": fam, "hour_utc": h, **r})
    return pd.DataFrame(wd_rows), pd.DataFrame(hr_rows)


def yearly_table(all_df):
    rows = []
    if all_df.empty:
        return pd.DataFrame(rows)
    for (fam, y), g in all_df.groupby(["family", "year"]):
        rows.append({"family": fam, "year": int(y), **_agg(g)})
    return pd.DataFrame(rows)
