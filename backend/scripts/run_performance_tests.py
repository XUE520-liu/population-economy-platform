import requests
import sqlite3
import statistics
import tempfile
import time
import threading
import os
from datetime import datetime

BASE_URL = "http://127.0.0.1:8000"
TEST_RESULTS = []

def log_result(name, endpoint, method, params, status_code, latency_ms, success=True, error=""):
    TEST_RESULTS.append({
        "name": name,
        "endpoint": endpoint,
        "method": method,
        "status": "✅" if success else "❌",
        "status_code": status_code,
        "latency_ms": latency_ms,
        "params": params,
        "error": error
    })

def test_api(name, endpoint, method="GET", params=None, json=None):
    url = f"{BASE_URL}{endpoint}"
    start = time.time()
    try:
        if method == "GET":
            resp = requests.get(url, params=params)
        else:
            resp = requests.post(url, params=params, json=json)
        latency_ms = (time.time() - start) * 1000
        success = 200 <= resp.status_code < 300
        log_result(name, endpoint, method, params, resp.status_code, round(latency_ms, 2), success, 
                   resp.text[:100] if not success else "")
        return resp
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        log_result(name, endpoint, method, params, 0, round(latency_ms, 2), False, str(e)[:100])
        return None

def concurrent_test(endpoint, method="GET", params=None, json=None, count=10):
    results = []
    def worker():
        url = f"{BASE_URL}{endpoint}"
        s = time.time()
        try:
            if method == "GET":
                requests.get(url, params=params)
            else:
                requests.post(url, params=params, json=json)
            results.append(time.time() - s)
        except:
            results.append(0)
    threads = [threading.Thread(target=worker) for _ in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    valid = [r for r in results if r > 0]
    if valid:
        avg_ms = sum(valid) / len(valid) * 1000
        max_ms = max(valid) * 1000
        min_ms = min(valid) * 1000
        return round(min_ms, 2), round(avg_ms, 2), round(max_ms, 2)
    return None, None, None


def http_read_bench(path, threads=20, duration=3.0):
    """循环压单个只读接口，返回 QPS 与分位延迟（ADR-001 第 3 节容量基线用）。

    Args:
        path: 以 ``/`` 开头的接口路径。
        threads: 并发线程数。
        duration: 持续秒数。

    Returns:
        dict: path / threads / requests / qps / p50_ms / p95_ms / p99_ms / max_ms / errors
    """
    stop = time.time() + duration
    latencies = []
    errors = []
    lock = threading.Lock()

    def worker():
        local = []
        while time.time() < stop:
            t0 = time.perf_counter()
            try:
                resp = requests.get(BASE_URL + path, timeout=5)
                if resp.status_code == 200:
                    local.append((time.perf_counter() - t0) * 1000)
                else:
                    with lock:
                        errors.append(resp.status_code)
            except Exception as exc:  # 压测脚本：记录失败即可
                with lock:
                    errors.append(str(exc)[:40])
        with lock:
            latencies.extend(local)

    workers = [threading.Thread(target=worker) for _ in range(threads)]
    started = time.perf_counter()
    for t in workers:
        t.start()
    for t in workers:
        t.join()
    elapsed = time.perf_counter() - started

    lat = sorted(latencies)
    if not lat:
        return {"path": path, "threads": threads, "requests": 0, "qps": 0,
                "p50_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None,
                "errors": len(errors)}

    def pct(q):
        return lat[min(len(lat) - 1, int(len(lat) * q))]

    return {
        "path": path,
        "threads": threads,
        "requests": len(lat),
        "qps": round(len(lat) / elapsed, 1),
        "p50_ms": round(statistics.median(lat), 1),
        "p95_ms": round(pct(0.95), 1),
        "p99_ms": round(pct(0.99), 1),
        "max_ms": round(lat[-1], 1),
        "errors": len(errors),
    }


def sqlite_write_bench(seq_count=200, workers=10, per_worker=30):
    """用临时库测 SQLite 单写锁写入吞吐（默认 rollback journal，单行事务）。

    Returns:
        dict: sequential{wps} / concurrent{threads, attempts, succeeded, lock_errors, wps}
    """
    tmp_dir = tempfile.mkdtemp(prefix="sqlite_bench_")
    db_path = os.path.join(tmp_dir, "bench.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT)")
    conn.commit()
    conn.close()

    def one_write():
        c = sqlite3.connect(db_path, timeout=5)
        try:
            c.execute("INSERT INTO t (title) VALUES (?)", ("payload",))
            c.commit()
        finally:
            c.close()

    t0 = time.perf_counter()
    for _ in range(seq_count):
        one_write()
    seq_elapsed = time.perf_counter() - t0

    ok, fail = [], []
    lock = threading.Lock()

    def worker():
        local_ok = 0
        local_fail = 0
        for _ in range(per_worker):
            try:
                one_write()
                local_ok += 1
            except sqlite3.OperationalError:
                local_fail += 1
        with lock:
            ok.append(local_ok)
            fail.append(local_fail)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    t1 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    conc_elapsed = time.perf_counter() - t1

    try:
        os.remove(db_path)
        os.rmdir(tmp_dir)
    except OSError:
        pass  # 临时文件清理失败不影响压测结果

    return {
        "sequential": {
            "writes": seq_count,
            "seconds": round(seq_elapsed, 3),
            "wps": round(seq_count / seq_elapsed, 1),
        },
        "concurrent": {
            "threads": workers,
            "attempts": workers * per_worker,
            "succeeded": sum(ok),
            "lock_errors": sum(fail),
            "seconds": round(conc_elapsed, 3),
            "wps": round(sum(ok) / conc_elapsed, 1),
        },
    }

def run_all_tests():
    print("=" * 80)
    print("📊 人口与经济数据分析平台 - 全面性能测试")
    print(f"测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"测试地址: {BASE_URL}")
    print("=" * 80 + "\n")

    print("=" * 60)
    print("第一部分: 人口数据API测试")
    print("=" * 60)

    test_api("获取地区列表", "/api/locations")
    test_api("获取人口数据(World)", "/api/population", params={"location": "World"})
    test_api("获取人口排名", "/api/ranking")
    test_api("获取属性序列(World人口)", "/api/attribute-series", params={"location": "World", "attribute": "TPopulation1July"})
    test_api("获取多指标(China)", "/api/indicators", params={"location": "China", "start_year": 2000, "end_year": 2023})
    test_api("获取地球数据", "/api/globe-data")

    print("\n" + "=" * 60)
    print("第二部分: 机器学习预测API测试")
    print("=" * 60)

    test_api("获取可预测国家", "/api/countries")
    test_api("训练模型(USA)", "/api/train", method="POST", params={"location": "USA", "train_start": 1960, "train_end": 2020})
    test_api("人口预测(CHN)", "/api/predict", method="POST", json={"location": "CHN", "train_start": 1960, "train_end": 2020, "prediction_years": 10})
    test_api("SHAP分析(CHN)", "/api/shap", params={"location": "CHN"})

    print("\n" + "=" * 60)
    print("第三部分: 经济数据API测试")
    print("=" * 60)

    test_api("获取经济国家列表", "/api/economy/countries")
    test_api("获取经济指标列表", "/api/economy/indicators")
    test_api("获取国家多指标(China)", "/api/economy/country-indicators", params={"country": "China", "start_year": 2000, "end_year": 2023})
    test_api("获取经济趋势(China GDP)", "/api/economy/trend", params={"country": "China", "indicator": "GDP_current_USD"})
    test_api("获取经济摘要(China GDP)", "/api/economy/summary", params={"country": "China", "indicator": "GDP_current_USD"})
    test_api("经济预测(China GDP)", "/api/economy/forecast", params={"country": "China", "indicator": "GDP_current_USD", "steps": 5})

    print("\n" + "=" * 60)
    print("第四部分: 3D可视化API测试")
    print("=" * 60)

    test_api("获取3D数据", "/api/3d/data")

    print("\n" + "=" * 60)
    print("第五部分: 并发性能测试")
    print("=" * 60)

    min_ms, avg_ms, max_ms = concurrent_test("/api/locations", count=10)
    if avg_ms:
        print(f"并发10请求 /api/locations: 最小={min_ms}ms, 平均={avg_ms}ms, 最大={max_ms}ms")

    min_ms, avg_ms, max_ms = concurrent_test("/api/attribute-series", params={"location": "World", "attribute": "TPopulation1July"}, count=10)
    if avg_ms:
        print(f"并发10请求 /api/attribute-series: 最小={min_ms}ms, 平均={avg_ms}ms, 最大={max_ms}ms")

    min_ms, avg_ms, max_ms = concurrent_test("/api/economy/trend", params={"country": "China", "indicator": "GDP_current_USD"}, count=10)
    if avg_ms:
        print(f"并发10请求 /api/economy/trend: 最小={min_ms}ms, 平均={avg_ms}ms, 最大={max_ms}ms")

    print("\n" + "=" * 60)
    print("第六部分: 模型训练性能测试")
    print("=" * 60)

    cache_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_cache", "JPN.pkl")
    if os.path.exists(cache_path):
        os.remove(cache_path)
        print("已清除JPN模型缓存")
    
    start = time.time()
    resp = requests.post(f"{BASE_URL}/api/train", params={"location": "JPN", "train_start": 1960, "train_end": 2020})
    train_time = (time.time() - start) * 1000
    print(f"首次训练JPN模型: {round(train_time, 2)}ms (状态码: {resp.status_code})")

    start = time.time()
    resp = requests.post(f"{BASE_URL}/api/train", params={"location": "JPN", "train_start": 1960, "train_end": 2020})
    train_time_cached = (time.time() - start) * 1000
    print(f"缓存后训练JPN模型: {round(train_time_cached, 2)}ms (状态码: {resp.status_code})")

    print("\n" + "=" * 60)
    print("第七部分: 数据加载性能测试")
    print("=" * 60)

    import sys
    # scripts/ -> backend/ so the `app` package is importable
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    start = time.time()
    from app.services.predict.data_loader import load_population_data
    df_pop = load_population_data()
    load_time = (time.time() - start) * 1000
    print(f"加载人口数据: {round(load_time, 2)}ms, 行数: {len(df_pop)}, 国家数: {df_pop['iso_code'].nunique()}")

    start = time.time()
    from app.services.economy.data_loader import load_economy_data
    df_econ = load_economy_data()
    load_time = (time.time() - start) * 1000
    print(f"加载经济数据: {round(load_time, 2)}ms, 行数: {len(df_econ)}")

    print("\n" + "=" * 60)
    print("第八部分: 容量基线测量（ADR-001 第 3 节回填用）")
    print("=" * 60)

    for path in (
        "/api/economy/indicators",
        "/api/locations",
        "/api/ranking",
        "/api/population?location=World",
    ):
        stat = http_read_bench(path, threads=20, duration=3.0)
        print(
            f"20 并发 {stat['path']}: QPS={stat['qps']} P50={stat['p50_ms']}ms "
            f"P95={stat['p95_ms']}ms P99={stat['p99_ms']}ms 错误={stat['errors']}"
        )

    for path in ("/api/economy/indicators", "/api/locations"):
        stat = http_read_bench(path, threads=100, duration=3.0)
        print(
            f"100 并发 {stat['path']}: QPS={stat['qps']} P50={stat['p50_ms']}ms "
            f"P95={stat['p95_ms']}ms P99={stat['p99_ms']}ms 错误={stat['errors']}"
        )

    write_stats = sqlite_write_bench()
    print(f"SQLite 顺序写入: {write_stats['sequential']['wps']} 写/秒")
    print(
        f"SQLite 并发写入({write_stats['concurrent']['threads']}线程): "
        f"成功={write_stats['concurrent']['succeeded']} "
        f"锁冲突={write_stats['concurrent']['lock_errors']} "
        f"有效={write_stats['concurrent']['wps']} 写/秒"
    )

    print("\n" + "=" * 80)
    print("📈 测试结果汇总")
    print("=" * 80)

    print(f"\n{'序号':<4} {'名称':<30} {'端点':<40} {'状态':<6} {'耗时(ms)':<10}")
    print("-" * 100)
    for i, res in enumerate(TEST_RESULTS, 1):
        print(f"{i:<4} {res['name']:<30} {res['endpoint']:<40} {res['status']:<6} {res['latency_ms']:<10}")

    success_count = sum(1 for r in TEST_RESULTS if r["status_code"] != 0)
    fail_count = len(TEST_RESULTS) - success_count
    avg_latency = sum(r["latency_ms"] for r in TEST_RESULTS) / len(TEST_RESULTS)

    print("\n" + "=" * 80)
    print(f"测试统计: 总计 {len(TEST_RESULTS)} 项, 成功 {success_count} 项, 失败 {fail_count} 项")
    print(f"平均响应时间: {round(avg_latency, 2)}ms")
    print("=" * 80)

    if fail_count > 0:
        print("\n❌ 失败的测试项:")
        for res in TEST_RESULTS:
            if res["status_code"] == 0 or res["status_code"] >= 400:
                print(f"  - {res['name']} ({res['endpoint']}): {res['status_code']} - {res['error']}")

if __name__ == "__main__":
    run_all_tests()