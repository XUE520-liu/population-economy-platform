"""用户自定义预测功能 —— 修复后端到端测试。

覆盖：训练/预测/敏感度/参数依据/缓存命中/数学约束/异常路径/JSON 序列化。
运行方式（在 backend 目录下）：python test_user_predict_fix.py
"""
import time
import sys
import traceback

try:
    from fastapi.testclient import TestClient
    from app.main import app
    from app.dependencies import reset_rate_limit
except Exception:
    print("❌ 导入 app.main 失败：")
    traceback.print_exc()
    sys.exit(1)

client = TestClient(app)

PASS, FAIL = 0, 0
results = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        results.append(("PASS", name, detail))
        print(f"  ✅ {name}" + (f"  [{detail}]" if detail else ""))
    else:
        FAIL += 1
        results.append(("FAIL", name, detail))
        print(f"  ❌ {name}" + (f"  [{detail}]" if detail else ""))


def post(path, body):
    return client.post(path, json=body)


def get(path):
    return client.get(path)


PRE = "/api/user-predict"
BASE_TRAIN = dict(
    location="World", target="TPopulation1July",
    train_start=1950, train_end=2020, forecast_years=25, extrap_method="linear",
)

print("=" * 70)
print("用户自定义预测 · 端到端测试")
print("=" * 70)

reset_rate_limit("all")

# 1. 基础信息接口
print("\n[1] 基础信息接口")
try:
    r = get(f"{PRE}/locations")
    check("GET /locations", r.status_code == 200 and len(r.json().get("data", {}).get("locations", [])) > 0,
          f"status={r.status_code}")
    r = get(f"{PRE}/targets")
    check("GET /targets", r.status_code == 200 and len(r.json().get("data", {}).get("targets", r.json().get("data", {}))) >= 1,
          f"status={r.status_code}")
    r = get(f"{PRE}/indicators?location=World")
    ok = r.status_code == 200
    if ok:
        # 关键：能 JSON 解析说明没有 NaN/inf 泄漏
        _ = r.json()
    check("GET /indicators (World)", ok, f"status={r.status_code}")
except Exception as e:
    check("基础信息接口", False, repr(e))

# 2. 训练
print("\n[2] 训练 & 参数依据")
t0 = time.perf_counter()
r = post(f"{PRE}/train", BASE_TRAIN)
t_train1 = (time.perf_counter() - t0) * 1000
data = r.json().get("data", {}) if r.status_code == 200 else {}
check("POST /train (首次)", r.status_code == 200 and len(data.get("models", [])) >= 1,
      f"status={r.status_code}, {t_train1:.0f}ms, models={len(data.get('models', []))}")
check("训练回显 train_start", data.get("train_start") == 1950, f"={data.get('train_start')}")
check("训练回显 forecast_years", data.get("forecast_years") == 25, f"={data.get('forecast_years')}")
check("返回 growth_bounds", isinstance(data.get("growth_bounds"), list) and len(data["growth_bounds"]) == 2,
      f"={data.get('growth_bounds')}")
fy = data.get("future_years", [])
check("返回 demographic_baseline(理论基线)",
      isinstance(data.get("demographic_baseline"), list) and len(data["demographic_baseline"]) == len(fy),
      f"len={len(data.get('demographic_baseline', []))} vs years={len(fy)}")
check("无 NaN 泄漏(r2 可为 null)", all(m.get("r2") is None or isinstance(m.get("r2"), (int, float)) for m in data.get("models", [])))

# 3. 训练缓存命中（同参数第二次应更快且一致）
print("\n[3] 缓存命中 & 训练命中即返回")
reset_rate_limit("all")
t0 = time.perf_counter()
r2 = post(f"{PRE}/train", BASE_TRAIN)
t_train2 = (time.perf_counter() - t0) * 1000
d2 = r2.json().get("data", {}) if r2.status_code == 200 else {}
check("POST /train (缓存命中)", r2.status_code == 200, f"status={r2.status_code}, {t_train2:.0f}ms")
check("缓存命中返回一致 best_model", d2.get("best_model") == data.get("best_model"),
      f"{d2.get('best_model')} vs {data.get('best_model')}")

# 4. 预测（携带训练参数）
print("\n[4] 预测（参数依据 + 数学约束）")
fbody = dict(BASE_TRAIN, model_name=data.get("best_model", "linear"), overrides={"CBR": 30})
r = post(f"{PRE}/forecast", fbody)
fd = r.json().get("data", {}) if r.status_code == 200 else {}
mod = fd.get("modified_forecast", [])
finite = all(isinstance(v, (int, float)) and v == v and abs(v) < 1e300 for v in mod)
check("POST /forecast (训练后)", r.status_code == 200 and len(mod) == len(fy),
      f"status={r.status_code}, len={len(mod)}")
check("预测值有限(无 inf/nan)", finite and len(mod) > 0)
check("返回人口平衡理论预测", isinstance(fd.get("demographic_forecast"), list) and len(fd["demographic_forecast"]) == len(fy),
      f"len={len(fd.get('demographic_forecast', []))}")

# 4b. 未训练参数 -> 404（不再自动训练）
print("\n[4b] 未训练参数直接预测 -> 404")
fbody_bad = dict(BASE_TRAIN, train_start=1900, model_name="linear")
r = post(f"{PRE}/forecast", fbody_bad)
check("未训练参数 -> 404", r.status_code == 404, f"status={r.status_code}")

# 4c. 覆盖数组长度错误 -> 400
print("\n[4c] 覆盖数组长度错误 -> 400")
r = post(f"{PRE}/forecast", dict(BASE_TRAIN, model_name="linear",
                                overrides={"CBR": [1.0, 2.0]}))
check("覆盖长度不符 -> 400", r.status_code == 400, f"status={r.status_code}")

# 4d. 极端覆盖值 -> 被夹到物理域，不崩溃
print("\n[4d] 极端覆盖值 -> 夹到物理域仍 200")
r = post(f"{PRE}/forecast", dict(BASE_TRAIN, model_name="linear", overrides={"CBR": 1e300}))
fd2 = r.json().get("data", {}) if r.status_code == 200 else {}
mod2 = fd2.get("modified_forecast", [])
check("极端覆盖值 -> 200 且有限", r.status_code == 200 and
      all(isinstance(v, (int, float)) and v == v and abs(v) < 1e300 for v in mod2),
      f"status={r.status_code}")

# 5. 敏感度
print("\n[5] 敏感度分析")
r = post(f"{PRE}/sensitivity", dict(BASE_TRAIN, model_name="linear", indicator="CBR", num_points=20))
sd = r.json().get("data", {}) if r.status_code == 200 else {}
preds = sd.get("predictions", [])
check("POST /sensitivity", r.status_code == 200 and len(preds) == 20, f"status={r.status_code}, len={len(preds)}")
check("敏感度预测有限", all(isinstance(v, (int, float)) and v == v for v in preds))

# 6. 异常路径
print("\n[6] 异常路径")
reset_rate_limit("all")
r = post(f"{PRE}/train", dict(BASE_TRAIN, target="BAD_TARGET"))
check("非法 target -> 400", r.status_code == 400, f"status={r.status_code}")
r = post(f"{PRE}/train", dict(BASE_TRAIN, location="NOT_A_COUNTRY"))
check("未知地区 -> 400", r.status_code == 400, f"status={r.status_code}")
r = get(f"{PRE}/indicators?location=NOT_A_COUNTRY")
check("未知地区 indicators -> 404", r.status_code == 404, f"status={r.status_code}")

# 汇总
print("\n" + "=" * 70)
print(f"测试汇总：PASS={PASS}  FAIL={FAIL}")
for status, name, detail in results:
    if status == "FAIL":
        print(f"   FAIL -> {name}  [{detail}]")
print("=" * 70)
sys.exit(1 if FAIL else 0)
