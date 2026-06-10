"""End-to-end engine tests over the bundled samples. Run: python tests/test_engine.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from labelcheck.engine import verify, Status

S = os.path.join(os.path.dirname(__file__), "..", "samples")

def t(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name

r = verify(os.path.join(S, "old_tom_bourbon.png"), dict(
    brand_name="OLD TOM DISTILLERY", class_type="Kentucky Straight Bourbon Whiskey",
    alcohol_content=45, net_contents="750 mL"))
t("compliant label passes", r.overall is Status.PASS)
t("latency under 5s budget", r.elapsed_ms < 5000)

r = verify(os.path.join(S, "coastal_pine_gin.png"), dict(
    brand_name="COASTAL PINE", alcohol_content=44, net_contents="750 mL"))
f = {x.field: x for x in r.fields}
t("ABV mismatch fails", f["alcohol_content"].status is Status.FAIL)
t("title-case warning prefix fails", f["government_warning"].status is Status.FAIL)

r = verify(os.path.join(S, "silver_creek_wine.png"), dict(
    brand_name="Silver Creek Vineyards", alcohol_content=13.5))
f = {x.field: x for x in r.fields}
t("missing warning fails", f["government_warning"].status is Status.FAIL)
t("casing-variant brand still matches", f["brand_name"].status in (Status.PASS, Status.REVIEW))

print("all tests passed")
