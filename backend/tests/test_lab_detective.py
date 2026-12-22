# -*- coding: utf-8 -*-
"""Offline tests for the data detective service.

    python -m unittest tests.test_lab_detective -v

LLM calls are mocked and embeddings are forced to fail so the store runs
in local keyword mode; no network is used.
"""
import os
import sys
import tempfile
import unittest

import pandas as pd

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.lab import common, detective
from app.utils.exceptions import AuthException

AGE_COLS = ["pop_sample_total", "pop_age_0_14", "pop_age_15_64",
            "pop_age_65_plus", "dep_total", "dep_youth", "dep_old"]


def make_panel() -> pd.DataFrame:
    """Beijing peaks 2014 then shrinks and crosses every aging threshold;
    Heilongjiang peaks 2010; Guangdong/Tibet grow."""
    rows = []
    paths = {
        "110000": ("北京", lambda j: 2000 + 30 * j if j <= 14
                   else 2420 - 20 * (j - 14)),
        "230000": ("黑龙江", lambda j: 3800 + 5 * j if j <= 10
                   else 3850 - 8 * (j - 10)),
        "440000": ("广东", lambda j: 10000 + 100 * j),
        "540000": ("西藏", lambda j: round(300 * (1.01 ** j), 2)),
    }
    for code, (name, f) in paths.items():
        for j, y in enumerate(range(2000, 2025)):
            row = {"province_code": code, "province_name": name, "year": y,
                   "pop_total": round(f(j), 2),
                   "gdp": round(f(j) * 3.0, 2),
                   "gdp_per_capita": round(f(j) * 1.5, 2),
                   "pop_urban_stock": round(f(j) * 0.6, 2),
                   "urban_rate": round(40.0 + 1.2 * j, 2),
                   "birth_rate": round(12.0 - 0.2 * j, 2),
                   "death_rate": round(5.0 + 0.05 * j, 2)}
            for c in AGE_COLS:
                row[c] = None
            if y >= 2002 and y != 2010:
                k = y - 2002
                if code == "110000":
                    s65 = 6.0 + 15.0 * k / 22.0
                    s014 = 20.0 - 5.0 * k / 22.0
                elif code == "230000":
                    s65 = 8.0 + 10.0 * k / 22.0
                    s014 = 20.0 - 3.0 * k / 22.0
                elif code == "440000":
                    s65, s014 = 7.0 + 2.0 * k / 22.0, 22.0
                else:
                    s65, s014 = 5.0, 28.0
                s1564 = 100.0 - s65 - s014
                total = 10000
                row["pop_sample_total"] = total
                row["pop_age_0_14"] = round(total * s014 / 100.0)
                row["pop_age_15_64"] = round(total * s1564 / 100.0)
                row["pop_age_65_plus"] = round(total * s65 / 100.0)
                row["dep_youth"] = round(s014 / s1564 * 100.0, 1)
                row["dep_old"] = round(s65 / s1564 * 100.0, 1)
                row["dep_total"] = round((s014 + s65) / s1564 * 100.0, 1)
            rows.append(row)
    return pd.DataFrame(rows)


class DetectiveFactTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self._orig = common.get_panel
        common.get_panel = lambda force=False: self.panel
        self.facts = detective.build_facts(self.panel)

    def tearDown(self):
        common.get_panel = self._orig

    def test_fact_corpus_shape(self):
        # 4 provinces x ~14 facts each (latest levels, age, changes, ...)
        self.assertGreater(len(self.facts), 40)
        cats = {f["category"] for f in self.facts}
        for f in self.facts:
            self.assertTrue(f["text"].endswith(("。", "！")))
            self.assertIn("province_name", f)
            self.assertIsInstance(f["year"], int)
            self.assertIn(f["category"],
                          {"level", "age", "age_milestone", "age_ranking",
                           "contraction", "contraction_overview", "national",
                           "change", "extreme"})
        self.assertTrue({"level", "age", "age_milestone", "contraction",
                         "national", "change", "extreme"} <= cats)

    def test_facts_ground_real_values(self):
        texts = [f["text"] for f in self.facts]
        # Beijing contraction fact references its streak / drawdown
        self.assertTrue(any("北京常住人口同比减少" in t for t in texts))
        # Beijing crosses 14% (aged society milestone)
        self.assertTrue(any("北京" in t and "老龄社会" in t for t in texts))
        # national turning-point / aggregate fact exists
        self.assertTrue(any("31个省级行政区合计常住人口" in t for t in texts))
        # long-horizon change facts
        self.assertTrue(any("累计变化" in t for t in texts))

    def test_version_stable(self):
        v1 = detective.facts_version(self.facts)
        v2 = detective.facts_version(detective.build_facts(self.panel))
        self.assertEqual(v1, v2)
        self.assertRegex(v1, r"^[0-9a-f]{12}$")


class DetectiveKeywordTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self.facts = detective.build_facts(self.panel)

    def test_province_topic_retrieval(self):
        hits = detective._keyword_search("黑龙江 常住人口 减少", self.facts, 5)
        self.assertTrue(hits)
        self.assertEqual(hits[0]["province_name"], "黑龙江")
        self.assertEqual(hits[0]["category"], "contraction")

    def test_province_name_bonus(self):
        hits = detective._keyword_search("广东的GDP是多少", self.facts, 5)
        self.assertTrue(any(f["province_name"] == "广东"
                            and f["indicator"] == "gdp" for f in hits[:3]))

    def test_empty_query(self):
        self.assertEqual(detective._keyword_search("", self.facts, 5), [])


class GuardTestCase(unittest.TestCase):
    def test_clean_text_passes(self):
        text = "2024年黑龙江常住人口同比减少1.08%，已连续减少14年。"
        self.assertEqual(detective.guard_answer(text), text)

    def test_leaks_are_blocked(self):
        for leak in ["请看 county_shrink.html 页面",
                     "接口是 https://example.com/api",
                     "文件在 backend/app/services/lab/anomaly.py",
                     "打开 localhost:8000/docs",
                     "数据存在 silver_panel 里",
                     "路径 D:/data/panel.duckdb"]:
            self.assertEqual(detective.guard_answer(leak),
                             detective.LEAK_FALLBACK, leak)

    def test_empty_reply(self):
        self.assertEqual(detective.guard_answer(""), detective.LEAK_FALLBACK)

    def test_system_words_masked(self):
        out = detective.guard_answer("根据【事实清单】检索到的结果，北京在减少。")
        self.assertNotIn("事实清单", out)
        self.assertNotIn("检索", out)
        self.assertIn("北京", out)

    def test_sanitize(self):
        self.assertEqual(detective.sanitize_question("  北京人口  "), "北京人口")
        q = detective.sanitize_question("x" * 500)
        self.assertLessEqual(len(q), detective.MAX_QUESTION)


class AnswerTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel()
        self._tmp = tempfile.TemporaryDirectory()
        tmp = self._tmp.name
        self._patches = {
            "DETECTIVE_DIR": tmp,
            "FACTS_FILE": os.path.join(tmp, "facts.json"),
            "STATE_FILE": os.path.join(tmp, "state.json"),
            "CHROMA_DIR": os.path.join(tmp, "chroma"),
        }
        self._saved = {k: getattr(detective, k) for k in self._patches}
        for k, v in self._patches.items():
            setattr(detective, k, v)
        self._orig_panel = common.get_panel
        common.get_panel = lambda force=False: self.panel
        # force offline keyword mode deterministically
        self._orig_embed = detective.embed_texts

        def _no_embed(texts):
            raise RuntimeError("offline test")

        detective.embed_texts = _no_embed
        detective._store = None
        self._orig_key = detective.AI_API_KEY
        detective.AI_API_KEY = "test-key"
        self._orig_llm = detective._call_dashscope_sync
        detective._get_store(force=True)

    def tearDown(self):
        common.get_panel = self._orig_panel
        detective.embed_texts = self._orig_embed
        detective.AI_API_KEY = self._orig_key
        detective._call_dashscope_sync = self._orig_llm
        for k, v in self._saved.items():
            setattr(detective, k, v)
        detective._store = None
        self._tmp.cleanup()

    def test_answer_with_mocked_llm(self):
        captured = {}

        def fake_llm(messages):
            captured["messages"] = messages
            return "2024年黑龙江常住人口同比减少1.08%，已连续减少14年。"

        detective._call_dashscope_sync = fake_llm
        res = detective.answer("黑龙江人口减少多少")
        self.assertEqual(res["mode"], "keyword")
        self.assertTrue(res["facts"])
        self.assertIn("1.08%", res["answer"])
        # facts were injected into the prompt
        user_msg = captured["messages"][-1]["content"]
        self.assertIn("【事实清单】", user_msg)
        self.assertIn("黑龙江", user_msg)

    def test_llm_leak_is_replaced(self):
        detective._call_dashscope_sync = lambda m: "请打开 county_shrink.html"
        res = detective.answer("去哪个文件")
        self.assertEqual(res["answer"], detective.LEAK_FALLBACK)

    def test_missing_api_key(self):
        detective.AI_API_KEY = ""
        with self.assertRaises(AuthException):
            detective.answer("北京人口")

    def test_empty_question(self):
        with self.assertRaises(ValueError):
            detective.answer("   ")


if __name__ == "__main__":
    unittest.main()
