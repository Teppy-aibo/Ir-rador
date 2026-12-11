"""5分足60日をCSVでログに出す（画像はこの環境で描く）。heavy-check から手動で動かす。対象は CODES。"""
from __future__ import annotations

from weekend_1205 import dl5m

CODES = ["1306", "6857", "8035", "6920", "6146", "4062", "285A", "5801", "5803", "9984"]


def main() -> None:
    d5 = dl5m(CODES)
    for code, b in d5.items():
        print(f"===CSV {code}===")
        for r in b.itertuples():
            print(f"{code},{r.d},{r.t},{r.o},{r.h},{r.l},{r.c},{int(r.v)}")
        print(f"===END {code}===")


if __name__ == "__main__":
    main()
