# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

import unittest

from rewind import diffing


class DecodeTests(unittest.TestCase):
    def test_utf8_text_with_bom(self):
        self.assertEqual(diffing.decode_text("﻿héllo\n".encode("utf-8")), "héllo\n")

    def test_binary_is_not_text(self):
        self.assertIsNone(diffing.decode_text(b"PK\x03\x04\x00\x00"))
        self.assertIsNone(diffing.decode_text(b"\xff\xfe\xfa"))
        self.assertIsNone(diffing.decode_text(None))


class TextDiffTests(unittest.TestCase):
    def test_counts_and_kinds(self):
        a = "one\ntwo\nthree\nfour\n"
        b = "one\ntwo!\nthree\nfive\nsix\n"
        d = diffing.text_diff(a, b)
        self.assertEqual(d["kind"], "text")
        kinds = [r["kind"] for r in d["allRows"]]
        self.assertEqual(kinds, ["same", "changed", "same", "changed", "added"])
        self.assertEqual((d["changed"], d["added"], d["removed"]), (2, 1, 0))

    def test_word_level_highlight(self):
        d = diffing.text_diff("Book the venue for March\n", "Book the venue for April\n")
        [row] = d["allRows"]
        self.assertEqual(row["left"], [["Book the venue for ", False], ["March", True]])
        self.assertEqual(row["right"], [["Book the venue for ", False], ["April", True]])

    def test_rewritten_line_is_highlighted_whole(self):
        d = diffing.text_diff("completely different words\n", "nothing in common here at all\n")
        self.assertEqual(d["allRows"][0]["left"], [["completely different words", True]])

    def test_long_unchanged_runs_fold_with_context(self):
        a = "".join(f"line {i}\n" for i in range(100))
        b = a.replace("line 50\n", "line fifty\n")
        rows = diffing.text_diff(a, b)["rows"]
        kinds = [r["kind"] for r in rows]
        self.assertEqual(kinds, ["fold"] + ["same"] * 3 + ["changed"] + ["same"] * 3 + ["fold"])
        self.assertEqual(rows[0]["count"], 47)
        self.assertEqual(rows[-1]["count"], 46)

    def test_line_ending_only_change_is_explained(self):
        d = diffing.text_diff("a\nb\n", "a\r\nb\r\n")
        self.assertEqual(d["kind"], "none")
        self.assertIn("line endings", d["reason"])

    def test_too_many_lines(self):
        big = "x\n" * (diffing.LINE_LIMIT + 1)
        self.assertEqual(diffing.text_diff(big, "y\n")["kind"], "none")


if __name__ == "__main__":
    unittest.main()
