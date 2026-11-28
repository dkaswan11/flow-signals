from flow_signals.data.occ import parse_series_search

TEXT = (
    "Series Search Results for SPY\n\n"
    "\t\tSeries/contract\t\tStrike\t\t\tOpen Interest\t\t\t\n"
    "ProductSymbol\tyear\tMonth\tDay\tInteger\tDec\tC/P\tCall\tPut\tPosition Limit\t\n"
    "2SPY  \t\t2026\t11\t25\t480\t560\t  P \t0\t297\t360000000\n"
    "SPY   \t\t2026\t11\t25\t550\t000\tC P \t12\t1349\t360000000\n"
    "SPY   \t\t2026\t12\t19\t727\t500\tC   \t40\t0\t360000000\n"
    "SPY   \t\t2026\t12\t19\t700\t000\t  P \t0\t77\t360000000\n"
)


def test_occ_rows_split_by_right_and_skip_adjusted_roots() -> None:
    frame, skipped = parse_series_search(TEXT, "SPY")
    assert skipped == 1
    rows = list(frame.itertuples(index=False, name=None))
    assert rows == [
        ("2026-11-25", 550.0, "C", 12.0),
        ("2026-11-25", 550.0, "P", 1349.0),
        ("2026-12-19", 727.5, "C", 40.0),
        ("2026-12-19", 700.0, "P", 77.0),
    ]
