import importlib.util
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "shard_budget", Path(__file__).resolve().parents[1] / "scripts/shard_budget.py"
)
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)

BARS = (180, 12, 85)
LOG = (
    "scripts/daily.sh fetch took 5.00 s, peak 1000 KB\n"
    "scripts/daily.sh build took 100.50 s, peak 8388608 KB\n"
)


def test_peak_is_the_build_line_in_gb():
    assert sb.peak_gb(LOG) == 8.0
    assert sb.peak_gb("scripts/daily.sh fetch took 1 s, peak 99999999 KB\n") is None
    assert sb.peak_gb("") is None


def test_bars_crossed_warn_and_equal_is_ok():
    table, warnings = sb.report(sb.rows(181, 12, 90, BARS))
    assert [w.split()[0] for w in warnings] == ["::warning::Wall", "::warning::Disk"]
    assert "| Peak memory (build) | 12.0 GB | 12 GB | ok |" in table


def test_missing_measurement_warns_without_failing():
    table, warnings = sb.report(sb.rows(10, None, 1, BARS))
    assert "| Peak memory (build) | not measured | 12 GB | ? |" in table
    assert len(warnings) == 1 and "not measured" in warnings[0]


def test_main_writes_summary_and_exits_zero(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BUDGET_WALL_MIN", "1")
    monkeypatch.setenv("BUDGET_PEAK_GB", "12")
    monkeypatch.setenv("BUDGET_DISK_GB", "100000")
    log = tmp_path / "t.log"
    log.write_text(LOG)
    out = tmp_path / "summary.md"
    argv = ["--start", str(time.time() - 7200), "--time-log", str(log), "--summary", str(out)]
    assert sb.main(argv) == 0
    assert "over the 1 min bar" in capsys.readouterr().out
    assert "### Shard budgets" in out.read_text()
    # no start, no log: everything unmeasured except disk, still exit 0
    assert sb.main(["--summary", str(out)]) == 0
    assert capsys.readouterr().out.count("not measured") == 2
