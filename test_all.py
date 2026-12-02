"""Unit tests for NewsScrapper core NLP, temporal, scoring, similarity, and price lookup."""
import sqlite3
import unittest
from datetime import datetime, timezone

from analysis import Index
from common import SCHEMA, extract_event_time, load_config, make_template, normalize, score_article, tokens
from data import Prices


class TestTextAndNLP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config()

    def test_normalize_persian_and_digits(self):
        raw = "قيمت دلار در تهران به ۲۹۷,۰۰۰ تومان رسيد؛ كاهش يافت!"
        norm = normalize(raw)
        self.assertEqual(norm, "قیمت دلار در تهران به 297000 تومان رسید کاهش یافت")

    def test_tokens_stopwords_and_synonyms(self):
        toks = tokens("The US dollar rises sharply in Tehran today", self.cfg)
        self.assertNotIn("the", toks)
        self.assertNotIn("in", toks)
        self.assertIn("usd", toks)
        self.assertIn("rise", toks)
        self.assertIn("iran", toks)

        fa_toks = tokens("افزایش قیمت دلار در تهران", self.cfg)
        self.assertIn("rise", fa_toks)
        self.assertIn("price", fa_toks)
        self.assertIn("usd", fa_toks)
        self.assertIn("iran", fa_toks)

    def test_make_template_strips_dates(self):
        t1, had1 = make_template(normalize("قیمت طلا و سکه امروز چهارشنبه ۱۱ آذر ۱۴۰۵"))
        t2, had2 = make_template(normalize("قیمت طلا و سکه دیروز سه شنبه ۱۰ آذر ۱۴۰۵"))
        self.assertEqual(had1, 1)
        self.assertEqual(had2, 1)
        self.assertEqual(t1, t2)

        t3, had3 = make_template(normalize("Central bank announces new policy"))
        self.assertEqual(had3, 0)
        self.assertEqual(t3, "central bank announces new policy")


class TestTemporalExtraction(unittest.TestCase):
    def test_english_relative_hours_ago(self):
        pub = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
        ev_ts, ev_utc, clue, lag = extract_event_time("Dollar jumped 3 hours ago in Tehran", pub_dt=pub)
        self.assertEqual(ev_ts, int(datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc).timestamp()))
        self.assertEqual(ev_utc, "2026-11-01 09:00")
        self.assertEqual(clue, "3h ago")
        self.assertEqual(lag, 3.0)

    def test_persian_noon_clue(self):
        pub = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)  # 15:30 IRST
        ev_ts, _, clue, lag = extract_event_time("این خبر ظهر امروز منتشر شد", pub_dt=pub, is_iran_local=True)
        self.assertIsNotNone(ev_ts)
        self.assertIn("ظهر امروز", clue)
        self.assertAlmostEqual(lag, 3.0, places=1)


class TestScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config()

    def test_relevant_vs_irrelevant(self):
        rel = score_article(
            "Iranian dollar surges in Tehran market",
            "Currency traders reported sharp moves.",
            "Reuters",
            False,
            self.cfg,
        )
        irr = score_article(
            "Local football team wins championship",
            "Sports fans celebrate in the stadium.",
            "Local Sports",
            False,
            self.cfg,
        )
        self.assertEqual(rel["relevant"], 1)
        self.assertEqual(irr["relevant"], 0)
        self.assertGreater(rel["score"], irr["score"])

    def test_recap_penalty(self):
        cat = score_article("قیمت دلار در تهران جهش کرد", "بازار ارز واکنش نشان داد", "Tejarat News", True, self.cfg)
        recap = score_article("قیمت دلار امروز + جدول", "قیمت دلار و سکه امروز", "Tejarat News", True, self.cfg)
        self.assertGreater(cat["score"], recap["score"])

    def test_subject_aware_rial_direction(self):
        rial_up = score_article("Iranian rial rises against US dollar in Tehran", "", "Reuters", False, self.cfg)
        rial_down = score_article("Iranian rial falls to record low against US dollar", "", "Reuters", False, self.cfg)
        self.assertEqual(rial_up["direction"], "down")
        self.assertEqual(rial_down["direction"], "up")

    def test_global_macro_trigger(self):
        macro = score_article("Federal Reserve hikes interest rate amid inflation", "FOMC statement moves gold", "Reuters", False, self.cfg)
        self.assertEqual(macro["relevant"], 1)


class TestIndexAndPrices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config()

    def test_index_similarity(self):
        rows = [
            {"id": 1, "title": "Iranian rial falls against US dollar", "summary": "Currency market drops in Tehran", "body": ""},
            {"id": 2, "title": "Iran rial drops vs dollar in Tehran", "summary": "Exchange rate moves sharply", "body": ""},
            {"id": 3, "title": "Bitcoin mining difficulty reaches new peak", "summary": "Crypto network hash rate climbs", "body": ""},
        ]
        idx = Index(rows, self.cfg)
        sim_same = idx.sim(1, 2)
        sim_diff = idx.sim(1, 3)
        self.assertGreater(sim_same, sim_diff)
        self.assertGreaterEqual(sim_same, 0.0)
        self.assertLessEqual(sim_same, 1.0)

    def test_prices_no_lookahead(self):
        db = sqlite3.connect(":memory:")
        db.executescript(SCHEMA)
        # 15-minute candles (res='15' -> 900s):
        # candle 1: [1000, 1900) close=100
        # candle 2: [1900, 2800) close=200
        db.executemany(
            "INSERT INTO candles(symbol, res, ts, o, c) VALUES(?,?,?,?,?)",
            [
                ("BTCIRT", "15", 1000, 95.0, 100.0),
                ("BTCIRT", "15", 1900, 100.0, 200.0),
            ],
        )
        p = Prices(db, self.cfg, symbol="BTCIRT", res="15")
        self.assertIsNone(p.at(1800))       # before first candle finishes at 1900
        self.assertEqual(p.at(1900), 100.0) # first candle just closed; second has not
        self.assertEqual(p.at(2799), 100.0) # still inside second candle -> no lookahead
        self.assertEqual(p.at(2800), 200.0) # second candle closed at 2800
        self.assertIsNone(p.at(10000))      # beyond max gap (4 * 900s)
        db.close()


if __name__ == "__main__":
    unittest.main()
