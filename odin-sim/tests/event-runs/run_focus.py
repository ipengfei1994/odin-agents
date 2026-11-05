"""关注度专一化的二十天信息流。上一轮 outputs/feed-30d 不覆盖。"""

from pathlib import Path

from run_two import PREFS, run_batch

OUT = Path(__file__).resolve().parents[3] / "outputs" / "feed-focus"


def main():
    if not PREFS.is_file():
        raise SystemExit(f"缺少喜好表 {PREFS}")
    run_batch(OUT, specialize=True, summary_name="processed_feed_focus_summary.json")


if __name__ == "__main__":
    main()
