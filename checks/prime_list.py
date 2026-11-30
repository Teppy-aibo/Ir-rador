"""プライム銘柄のコード一覧をログに出すだけ（Apps Script に貼る一覧を作る用）。"""
import argparse

from week_flow import prime_codes

if __name__ == "__main__":
    argparse.ArgumentParser().add_argument("--universe", default="")
    c = prime_codes()
    print("PRIME_COUNT", len(c))
    print("PRIME_CODES " + ",".join(c))
