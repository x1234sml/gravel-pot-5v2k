import csv
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
ENGINE = SKILL_DIR / "scripts" / "pipeline_engine.py"


def _run_engine(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(ENGINE), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestMultistepV6Upgrades(unittest.TestCase):
    def test_exclusion_ledger_drop_unmatched_and_deterministic_replay(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "main.csv").write_text(
                "id,grp,val\n"
                "1,A,10.0\n"
                "2,A,12.0\n"
                "3,B,20.0\n"
                "4,B,22.0\n"
                "5,B,-999\n"
                "6,C,30.0\n",
                encoding="utf-8",
            )
            (inp / "meta.csv").write_text(
                "id,site\n"
                "1,S1\n"
                "2,S1\n"
                "3,S2\n"
                "4,S2\n"
                "5,S2\n",
                encoding="utf-8",
            )
            spec = {
                "case_id": "V6-EXCL-001",
                "status": "answered",
                "primary_source": {"type": "file", "file": "main.csv"},
                "cleaning_steps": [
                    {"op": "mark_missing", "tokens_by_column": {"val": ["-999"]}},
                    {
                        "op": "left_join",
                        "file": "meta.csv",
                        "on": ["id"],
                        "columns": ["site"],
                        "validate": "one_to_one",
                        "drop_unmatched": True,
                    },
                    {"op": "drop_missing", "columns": ["val"]},
                ],
                "analyses": [
                    {"id": "D", "type": "describe", "columns": ["val"], "group_by": ["grp"]},
                ],
            }
            spec_p = work / "spec.json"
            work.mkdir()
            spec_p.write_text(json.dumps(spec), encoding="utf-8")

            proc = _run_engine(
                "run",
                "--input",
                str(inp),
                "--work",
                str(work),
                "--output",
                str(out),
                "--spec",
                str(spec_p),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)

            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["engine_version"], "6.0.0")
            self.assertTrue(val["passed"])
            self.assertTrue(val["valid"])
            self.assertTrue(val["scorecard"]["deterministic_replay_match"])

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["result"]["exclusion_summary"]["raw_n"], 6)
            self.assertEqual(res["result"]["exclusion_summary"]["included_n"], 4)
            self.assertEqual(res["result"]["exclusion_summary"]["excluded_n"], 2)

            with (out / "exclusion-ledger.csv").open(encoding="utf-8", newline="") as f:
                ex_rows = list(csv.DictReader(f))
            self.assertEqual(len(ex_rows), 6)
            by_row = {int(r["source_row"]): r for r in ex_rows}
            self.assertEqual(by_row[6]["outcome"], "excluded")
            self.assertEqual(by_row[6]["first_exclusion_op"], "left_join")
            self.assertEqual(by_row[5]["outcome"], "excluded")
            self.assertEqual(by_row[5]["first_exclusion_op"], "drop_missing")

            self.assertTrue((out / "stage-attrition.csv").is_file())
            self.assertTrue((out / "metric-provenance.json").is_file())
            self.assertTrue((out / "claim-provenance.csv").is_file())

    def test_order_independent_backfill_provenance_and_nonzero_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            work.mkdir()
            (inp / "data.csv").write_text(
                "arm,dose,y\n"
                "Ctrl,low,0.0004\n"
                "Ctrl,low,0.0006\n"
                "Ctrl,low,0.0005\n"
                "Trt,high,12.5\n"
                "Trt,high,13.5\n"
                "Trt,high,14.5\n",
                encoding="utf-8",
            )
            spec = {
                "case_id": "V6-BACKFILL-002",
                "status": "answered",
                "primary_source": {"type": "file", "file": "data.csv"},
                "cleaning_steps": [],
                "analyses": [
                    {"id": "D", "type": "describe", "columns": ["y"], "group_by": ["arm", "dose"]},
                    {"id": "G", "type": "group_compare", "group_cols": ["arm", "dose"], "value_col": "y"},
                ],
                "report_bindings": [
                    {
                        "name": "ctrl_mean",
                        "analysis_id": "D",
                        "group": {"dose": "low", "arm": "Ctrl"},
                        "field": "y",
                        "metric": "mean",
                    }
                ],
            }
            tpl_p = work / "tpl.md"
            tpl_p.write_text(
                "Order1={{D[arm=Ctrl, dose=low].y.mean:.2f}}; "
                "Order2={{D[dose=low, arm=Ctrl].y.mean:.2f}}; "
                "Bound={{ctrl_mean:.2f}}; "
                "Trt={{D[arm=Trt, dose=high].y.mean:.2f}}.\n",
                encoding="utf-8",
            )
            spec_p = work / "spec.json"
            spec_p.write_text(json.dumps(spec), encoding="utf-8")

            proc = _run_engine(
                "run",
                "--input",
                str(inp),
                "--work",
                str(work),
                "--output",
                str(out),
                "--spec",
                str(spec_p),
                "--report-template",
                str(tpl_p),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)

            report = (out / "analysis-report.md").read_text(encoding="utf-8")
            self.assertNotIn("{{", report)
            # Tiny non-zero mean (0.0005) must NOT round to 0.00
            self.assertNotIn("Order1=0.00;", report)
            self.assertIn("Trt=13.50.", report)
            self.assertIn("## Group Summary", report)

            with (out / "claim-provenance.csv").open(encoding="utf-8", newline="") as f:
                claims = list(csv.DictReader(f))
            self.assertEqual(len(claims), 4)
            self.assertEqual(claims[0]["rendered_value"], claims[1]["rendered_value"])
            self.assertEqual(claims[0]["rendered_value"], claims[2]["rendered_value"])
            for c in claims:
                s, e = int(c["start_char"]), int(c["end_char"])
                self.assertEqual(report[s:e], c["rendered_value"])

    def test_duplicate_group_disambiguation_and_spearman_alias(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            work.mkdir()
            # Two distinct group strings whose sanitized slugs AND 16-char prefixes collide
            (inp / "data.csv").write_text(
                "grp,x,y\n"
                "Long_Prefix_Name_Alpha,1,10\n"
                "Long_Prefix_Name_Alpha,2,20\n"
                "Long_Prefix_Name_Alpha,3,30\n"
                "Long_Prefix_Name_Beta,4,40\n"
                "Long_Prefix_Name_Beta,5,55\n"
                "Long_Prefix_Name_Beta,6,70\n",
                encoding="utf-8",
            )
            spec = {
                "case_id": "V6-SPEARMAN-003",
                "status": "answered",
                "primary_source": {"type": "file", "file": "data.csv"},
                "cleaning_steps": [],
                "analyses": [
                    {"id": "G", "type": "group_compare", "group_col": "grp", "value_col": "y"},
                    {"id": "S", "type": "spearman", "x_col": "x", "y_col": "y"},
                ],
            }
            spec_p = work / "spec.json"
            spec_p.write_text(json.dumps(spec), encoding="utf-8")

            proc = _run_engine(
                "run",
                "--input",
                str(inp),
                "--work",
                str(work),
                "--output",
                str(out),
                "--spec",
                str(spec_p),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            analyses = {a["id"]: a for a in res["result"]["analyses"]}
            # Spearman alias preserved from v4.1.3
            self.assertEqual(analyses["S"]["recommended_test"], "spearman")
            self.assertAlmostEqual(analyses["S"]["spearman_rho"], 1.0, places=6)
            # Both colliding groups preserved with distinct disambiguated display labels
            self.assertEqual(len(analyses["G"]["group_counts"]), 2)
            lmap = analyses["G"]["group_label_map"]
            self.assertEqual(len({v["display_label"] for v in lmap.values()}), 2)
            self.assertTrue(all(v["display_disambiguated"] for v in lmap.values()))

    def test_init_detects_integer_group_code_and_guards_empty_iqr(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            # Wine-like dataset where integer 'cultivar' (1,2,3) is a grouping code
            rows = ["cultivar,alcohol,malic_acid"]
            for i in range(18):
                c = (i % 3) + 1
                rows.append(f"{c},{12.0 + c + 0.1 * i:.2f},{1.5 + 0.2 * c + 0.05 * i:.2f}")
            (inp / "wine.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

            proc = _run_engine(
                "init",
                "--input",
                str(inp),
                "--work",
                str(work),
                "--output",
                str(out),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            starter = json.loads((work / "pipeline-spec.starter.json").read_text(encoding="utf-8"))
            gc = [a for a in starter["analyses"] if a.get("type") == "group_compare"]
            self.assertEqual(len(gc), 1)
            self.assertEqual(gc[0]["group_col"], "cultivar")
            self.assertNotEqual(gc[0]["value_col"], "cultivar")

            # Also verify categorical-only table does not emit an empty flag_outliers_iqr step
            inp2, work2, out2 = root / "in2", root / "work2", root / "out2"
            inp2.mkdir()
            (inp2 / "cats.csv").write_text("k,v\na,x\nb,y\na,z\nb,w\n", encoding="utf-8")
            proc2 = _run_engine(
                "init", "--input", str(inp2), "--work", str(work2), "--output", str(out2)
            )
            self.assertEqual(proc2.returncode, 0, proc2.stdout + "\n" + proc2.stderr)
            starter2 = json.loads((work2 / "pipeline-spec.starter.json").read_text(encoding="utf-8"))
            iqr_steps = [s for s in starter2["cleaning_steps"] if s.get("op") == "flag_outliers_iqr"]
            self.assertEqual(iqr_steps, [])


if __name__ == "__main__":
    unittest.main()
