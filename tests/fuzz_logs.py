"""
壞 Log 測試：把 tests/fixtures 的合成 Log 隨機弄壞（截斷、刪行、換序、亂碼、極端數字…），
再把每一個功能跑一遍，找出會當機、會卡住、或例外被程式默默吞掉的地方。

    python tests/fuzz_logs.py --seconds 120              每週維護用：跑 2 分鐘，種子用當天日期
    python tests/fuzz_logs.py --rounds 30 --seed 7       固定種子：結果每次都一樣
    python tests/fuzz_logs.py --rounds 1 --seed 1234567  重現某一輪（失敗訊息會印出該輪的種子）

一輪 = 隨機挑幾個 Log → 弄壞 → 分析 Log、介面健康檢查、Log 事件、拓樸圖、兩種季度比對全部執行。
有找到問題時結束碼為 1，並印出 Traceback 與重現用的種子。
"""
import argparse
import os
import random
import re
import sys
import tempfile
import time
import traceback
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import Cisco_Log_Analysis as cla  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
SLOW_SECONDS = 5.0          # 合成 Log 都在 1 MB 以下，單檔超過這個時間就是正規表示式卡住

# 會被 analyze_file 等函式接住例外的步驟：包一層把 Traceback 記下來，才不會漏掉「沒當機但資料不見了」
WATCHED = ("detect_type", "topo_info", "collect_neighbors", "collect_ha", "collect_lags", "collect_log_info",
           "collect_interfaces", "collect_config")

ODD_NUMBERS = ("0", "-1", "99999999999999999999", "1e9", "00", "4294967295", "", "N/A", "0.0", "--")
ODD_TEXT = ("\x00", "\x07", "\x1b[2J", "\x0b", "\ufffd", "\u3000", "😀", "=1+1", "<script>", "'", '"', "\\", "%", "(", "[", "*",
            "-" * 300, "A" * 5000)


def _lines(text, rng):
    """隨機挑一段行的範圍。"""
    n = max(1, len(text))
    a = rng.randrange(n)
    return a, min(n, a + rng.randint(1, max(1, min(200, n // 3))))


def _damage(text, rng, others):
    """對一份 Log 做一次破壞。"""
    kind = rng.randrange(13)
    lines = text.split("\n")
    a, b = _lines(lines, rng)
    if kind == 0:                                            # 收集到一半斷線
        return text[:rng.randrange(len(text) + 1)]
    if kind == 1:                                            # 開頭沒存到
        return text[rng.randrange(len(text) + 1):]
    if kind == 2:                                            # 少一段
        del lines[a:b]
    elif kind == 3:                                          # 重複一段
        lines[a:a] = lines[a:b]
    elif kind == 4:                                          # 順序亂掉
        part = lines[a:b]
        rng.shuffle(part)
        lines[a:b] = part
    elif kind == 5:                                          # 數字變成極端值
        for i in range(a, b):
            if rng.random() < 0.3:
                lines[i] = re.sub(r"\d+", lambda m: rng.choice(ODD_NUMBERS) if rng.random() < 0.4 else m.group(),
                                  lines[i])
    elif kind == 6:                                          # 混入控制碼、亂碼、公式開頭、超長字串
        for _ in range(rng.randint(1, 8)):
            i = rng.randrange(len(lines))
            p = rng.randrange(len(lines[i]) + 1)
            lines[i] = lines[i][:p] + rng.choice(ODD_TEXT) + lines[i][p:]
    elif kind == 7:                                          # 每行被終端機寬度切斷
        width = rng.choice((20, 40, 72))
        lines[a:b] = [ln[j:j + width] for ln in lines[a:b] for j in range(0, max(1, len(ln)), width)]
    elif kind == 8:                                          # 少一欄 / 多一欄
        for i in range(a, b):
            parts = lines[i].split(" ")
            if len(parts) > 2:
                if rng.random() < 0.5:
                    parts.pop(rng.randrange(len(parts)))
                else:
                    parts.insert(rng.randrange(len(parts)), rng.choice(("x", "-", "*", "")))
                lines[i] = " ".join(parts)
    elif kind == 9:                                          # 兩台的 Log 混在一起
        other = rng.choice(others).split("\n")
        c, d = _lines(other, rng)
        lines[a:a] = other[c:d]
    elif kind == 10:                                         # 前後空白、Tab、大小寫
        change = rng.choice((str.strip, str.upper, str.lower, lambda s: "  " + s, lambda s: s.replace("  ", "\t")))
        lines[a:b] = [change(ln) for ln in lines[a:b]]
    elif kind == 11:                                         # 冒號 / 逗號 / 斜線不見
        ch = rng.choice(":,/()")
        lines[a:b] = [ln.replace(ch, "") for ln in lines[a:b]]
    else:                                                    # 只剩指令、沒有輸出
        lines = [ln for ln in lines if re.match(r"^\S+[#>]", ln) or rng.random() < 0.2]
    return "\n".join(lines)


def _encode(text, rng):
    enc, eol = rng.choice(("utf-8", "utf-8", "utf-8-sig", "utf-16", "cp950")), rng.choice(("\n", "\r\n", "\r"))
    return text.replace("\n", eol).encode(enc, errors="replace")


def load_corpus(extra=()):
    """fixtures 每個子資料夾各是一組（同一組的設備彼此相連）。"""
    groups = []
    for base in (FIXTURES, *extra):
        for folder, _dirs, files in os.walk(base):
            group = [(f, cla.read_log(os.path.join(folder, f))) for f in sorted(files) if f.lower().endswith(cla.LOG_EXTS)]
            if group:
                groups.append(group)
    return sorted(groups, key=lambda g: g[0][0])


class Watch:
    """把被接住的例外記下來（只在測試期間替換函式，結束後還原）。"""

    def __enter__(self):
        self.caught, self.saved = [], []
        for name in WATCHED:
            self._wrap(cla, name)
        for cls in cla.PARSERS.values():
            for name in [m for m, _label in cls.STEPS] + ["generate_rows", "get_ap_rows"]:
                if hasattr(cls, name):
                    self._wrap(cls, name)
        return self

    def _wrap(self, owner, name):
        had, fn = name in vars(owner), getattr(owner, name)

        def call(*args, **kw):
            try:
                return fn(*args, **kw)
            except Exception:
                self.caught.append(traceback.format_exc())
                raise

        self.saved.append((owner, name, fn, had))
        setattr(owner, name, call)

    def __exit__(self, *_exc):
        for owner, name, fn, had in reversed(self.saved):
            if had:
                setattr(owner, name, fn)
            else:                                            # 繼承來的方法：拿掉包裝就會用回父類別的
                delattr(owner, name)


def _season(folder, work, tag):
    """一季的全部功能；回傳兩份報表的路徑。"""
    devices, aps, results = cla.analyze_folder(folder, log=lambda _m: None)
    maint, health = os.path.join(work, f"m{tag}.xlsx"), os.path.join(work, f"h{tag}.xlsx")
    cla.write_excel(maint, devices, aps)
    hr = cla.build_health(results)
    cla.health_log_lines(hr)
    cla.health_items(hr)
    cla.write_health_excel(health, hr)
    topo = cla.build_topology(results)
    cla.topology_log_lines(topo)
    cla.topology_html(topo)
    return maint, health, results


def run_round(seed, groups):
    """跑一輪，回傳問題清單 [(摘要, 詳細)]。"""
    rng = random.Random(seed)
    everything = [t for g in groups for _f, t in g]
    problems = []
    with tempfile.TemporaryDirectory() as work, Watch() as watch:
        try:
            seasons, parsed = [], []
            group = rng.choice(groups)
            picked = rng.sample(group, rng.randint(1, min(4, len(group))))
            for tag in "12":                                 # 上季 / 本季：同一批設備，各自弄壞
                folder = os.path.join(work, tag)
                os.mkdir(folder)
                for name, text in picked:
                    for _ in range(rng.randint(0, 4)):
                        text = _damage(text, rng, everything)
                    with open(os.path.join(folder, name), "wb") as f:
                        f.write(_encode(text, rng))
                maint, health, results = _season(folder, work, tag)
                seasons.append((maint, health))
                parsed.append(results)
                for r in results:
                    if r.seconds > SLOW_SECONDS:
                        problems.append((f"太慢：{r.source} 解析 {r.seconds:.1f} 秒", r.dev_type))
            diff = cla.build_config_diff(*parsed)
            cla.config_diff_log_lines(diff)
            cla.config_diff_html(diff)
            for old, new in zip(*seasons):
                out = cla.compare_any(old, new)
                out.write(os.path.join(work, "c.xlsx"))
                out.items(), out.summary(), out.counts(), out.log_lines()
        except Exception:
            problems.append((_where(traceback.format_exc()), traceback.format_exc()))
        problems += [(_where(tb), tb) for tb in watch.caught]
    return list(dict(problems).items())


def long_lines(groups, size=20000, limit=1.0):
    """
    每種設備各取一份 Log，插入超長的單行（空白、數字、同一個符號…），找出會讓正規表示式卡住的寫法。
    長度加倍、時間變四倍的規則在這個長度就會超過 1 秒（實際 Log 有過 41 萬字元的單行）。
    """
    fillers = {"空白": " ", "字母": "a", "數字": "1", "小數": "1.", "逗號": "1,", "冒號": "a: ", "單字": "ab ", "介面": "Gi1/0/1 ",
               "減號": "-", "IP": "10.1.1.1 ", "直線": "a|", "數字欄": "1 ", "斜線": "/", "MAC": "aabb.cc00.0001 ", "空行": "\n",
               "空白行": " \n", "提示符": "\nhost#show ver", "左括號": "(", "百分號": "%", "星號": "*", "等號": "a=b "}
    problems, seen = [], set()
    for group in groups:
        for name, text in group:
            kind = cla.detect_type(text)[0]
            if (kind, group[0][0]) in seen:
                continue
            seen.add((kind, group[0][0]))
            for label, unit in fillers.items():
                junk, broken = unit * (size // len(unit)), text
                for cut in (2 * len(text) // 3, len(text) // 3):
                    cut = broken.find("\n", cut) + 1
                    broken = broken[:cut] + junk + "\n" + broken[cut:]
                with tempfile.TemporaryDirectory() as d:
                    path = os.path.join(d, name)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(broken + junk)
                    r = cla.analyze_file(path)
                if r.seconds > limit or r.error or r.warnings:
                    problems.append((f"超長單行（{label}）：{kind} {name} {r.seconds:.1f} 秒", r.error or "、".join(r.warnings)))
    return problems


def _where(tb):
    """Traceback → 「例外 @ 主程式最後一個函式:行號」，用來合併同一個問題。"""
    spots = re.findall(r'Cisco_Log_Analysis\.py", line (\d+), in (\S+)', tb)
    kind = (re.findall(r"^([\w.]*(?:Error|Exception))\b", tb, re.M) or ["例外"])[-1]
    return f"{kind} @ {spots[-1][1]}:{spots[-1][0]}" if spots else f"{kind}（測試程式本身）"


def main():
    ap = argparse.ArgumentParser(description="把合成 Log 弄壞，找出會當機 / 卡住的地方")
    ap.add_argument("--seconds", type=float, default=0, help="跑多久（秒）")
    ap.add_argument("--rounds", type=int, default=0, help="跑幾輪")
    ap.add_argument("--seed", type=int, default=int(f"{date.today():%Y%m%d}") * 100000, help="起始種子（預設：當天日期）")
    ap.add_argument("--long-lines", action="store_true", help="另外測超長單行會不會卡住（約 10 秒）")
    ap.add_argument("--corpus", action="append", default=[], help="額外的 Log 資料夾（可重複；只在本機使用）")
    args = ap.parse_args()
    groups, t0, n, found = load_corpus(args.corpus), time.perf_counter(), 0, {}
    for title, detail in long_lines(groups) if args.long_lines else ():
        found[title] = detail
        print(f"\n■ {title}\n{detail}", flush=True)
    t0 = time.perf_counter()
    limit = args.rounds or (0 if args.seconds else 30)
    while (n < limit) if limit else (time.perf_counter() - t0 < args.seconds):
        for title, detail in run_round(args.seed + n, groups):
            if title not in found:
                found[title] = detail
                print(f"\n■ {title}\n  重現：python tests/fuzz_logs.py --rounds 1 --seed {args.seed + n}\n{detail}", flush=True)
        n += 1
    print(f"\n壞 Log 測試：{n} 輪、{time.perf_counter() - t0:.0f} 秒、找到 {len(found)} 種問題")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
