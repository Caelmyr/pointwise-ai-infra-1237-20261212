from __future__ import annotations

import unittest

from frosttrace.invariant_replay import (
    ReplayService,
    fuzz,
    merge_chunks,
    replay,
    replay_rows,
    split_rows,
)


class TestInvariantReplay(unittest.TestCase):
    def test_replay_finds_expected_candidate(self) -> None:
        signature = replay(replay_rows(), partitions=3)
        self.assertEqual(signature.candidate_ids, ("E2",))
        self.assertEqual(signature.rows[1], ("E2", "2.40", "frost_growth"))

    def test_split_and_merge_preserve_rows(self) -> None:
        chunks = split_rows(replay_rows(), 4)
        self.assertEqual(len(chunks), 4)
        self.assertEqual(merge_chunks(chunks), replay_rows())

    def test_partition_count_validation(self) -> None:
        with self.assertRaises(ValueError):
            split_rows(replay_rows(), 0)

    def test_fuzz_passes(self) -> None:
        result = fuzz(replay_rows(), trials=12, seed=41)
        self.assertTrue(result.passed)
        self.assertEqual(result.failures, ())

    def test_timestamp_translation_keeps_outcome(self) -> None:
        result = ReplayService().verify(trials=4)
        self.assertTrue(result["timestamp_translation_stable"])

    def test_bench_is_bounded_and_positive(self) -> None:
        result = ReplayService().bench(60)
        self.assertEqual(result["readings"], 60)
        self.assertGreater(result["throughput"], 0)
        self.assertGreater(result["peak_kib"], 0)


if __name__ == "__main__":
    unittest.main()
