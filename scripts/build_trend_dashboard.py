# 3선 추세선 대시보드(dashboards/추세선.html)를 만든다.
#
# 하는 일
#  1. data/stock/종목.csv 에 적힌 종목의 일봉 110개를 받는다 (토큰 없음). 오늘 봉은 빼고 전 거래일까지만 쓴다.
#     미국 지수(코드가 점으로 시작: .INX = S&P 500, .NDX = 나스닥 100)는 미국 장이 끝난 마지막 날까지 쓴다. 날짜는 미국 현지 날짜다.
#     국내 종가는 15:30 정규장 종가다. 네이버 일봉은 2026-09-14 부터 저녁 8시(애프터마켓) 가격이 종가로 들어가므로,
#     주식은 그날 이후 봉을 야후 파이낸스의 정규장 값으로 바꾸고, 마지막 종가를 네이버 15:30 분봉과 대조한다.
#  2. 선 3개를 계산한다.
#     - 1번 시가-종가 선: 첫 봉 시가 → 마지막 봉 종가
#     - 2번 고가-저가 선: 기간 최고가와 최저가를 직접 잇는 선
#     - 3번 가운데 교차선: 1번과 2번이 만나는 점을 지나고, 기울기가 두 선의 평균인 선.
#       이 선이 우상향이면 상승, 우하향이면 하락 추세다.
#     기준은 110일봉이고, 마지막 28개 봉으로 계산한 결과를 참고로 함께 보여 준다.
#  3. HTML 한 파일에 넣는다. 만든 뒤에는 인터넷 없이 열린다.
#
# 쓰는 법
#  python3 scripts/build_trend_dashboard.py
#  python3 scripts/build_trend_dashboard.py --asof 2026-06-30  지난 날짜의 종가를 마지막 봉으로 계산한다.
#      dashboards/추세선_2026-06-30.html 을 따로 만들고, 매일 갱신되는 화면과 GitHub 은 건드리지 않는다
#  python3 scripts/build_trend_dashboard.py --publish  자동 실행용 (trend-sync/run.sh 가 부른다).
#      새로 끝난 거래일이 없으면 아무것도 고치지 않고 끝낸다. 있으면 GitHub 에서 보이는 README.md 와 charts/ 그림도 만든다
import csv, html, json, os, re, subprocess, sys, datetime as dt, zoneinfo
from urllib.parse import quote

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BARS = 110  # 일봉 개수. 기준을 바꾸려면 이 숫자만 고친다
SHORT = 28  # 함께 보여 주는 짧은 기준. 같은 방법으로 마지막 28개 봉만 써서 계산한다
URL = "https://fchart.stock.naver.com/sise.nhn?symbol=%s&timeframe=day&count=%d&requestType=0"


AFTER_MARKET = "2026-09-14"  # 애프터마켓이 시작된 날
KST = zoneinfo.ZoneInfo("Asia/Seoul")
NY = zoneinfo.ZoneInfo("America/New_York")


def get(url):
    # 맥에 기본으로 있는 curl 로 받는다
    r = subprocess.run(["curl", "-sS", "-f", "-m", "20", "-A", "Mozilla/5.0", url], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("시세를 받지 못함: " + r.stderr.decode("utf-8", "replace").strip())
    return r.stdout


def regular_bars(code):
    # 야후 파이낸스의 정규장(09:00~15:30) 일봉. {날짜: [시가, 고가, 저가, 종가]}
    market = json.loads(get("https://m.stock.naver.com/api/stock/%s/basic" % quote(code)))["stockExchangeType"]["code"]
    raw = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/%s.%s?range=1y&interval=1d" % (quote(code), market)))
    res = raw["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    out = {}
    for i, t in enumerate(res["timestamp"]):
        v = [q[k][i] for k in ("open", "high", "low", "close")]
        if all(v):
            out[dt.datetime.fromtimestamp(t, KST).strftime("%Y-%m-%d")] = [float(x) for x in v]
    return out


def close_1530(code, day):
    # 네이버 분봉의 15:30 가격. 없으면 None
    d = day.replace("-", "")
    rows = json.loads(get("https://api.stock.naver.com/chart/domestic/item/%s/minute?startDateTime=%s1530&endDateTime=%s1530" % (quote(code), d, d)))
    return float(rows[-1]["currentPrice"]) if rows else None


def fetch_us(code, asof=None):
    # 미국 지수. 네이버 증권 해외 지수 일봉에서 장이 끝난 날만 쓴다
    now = dt.datetime.now(NY)
    base = dt.datetime.strptime(asof, "%Y-%m-%d") if asof else now
    start = (base - dt.timedelta(days=BARS * 2)).strftime("%Y%m%d")
    rows = json.loads(get("https://api.stock.naver.com/chart/foreign/index/%s/day?startDateTime=%s0000&endDateTime=%s2359" % (
        quote(code), start, now.strftime("%Y%m%d"))))
    # 뉴욕 시각 17시 전이면 오늘 봉은 아직 끝나지 않은 것으로 본다 (장 마감은 16시)
    last = now.strftime("%Y%m%d") if now.hour >= 17 else (now - dt.timedelta(days=1)).strftime("%Y%m%d")
    if asof:
        last = min(last, asof.replace("-", ""))
    bars = [["%s-%s-%s" % (r["localDate"][:4], r["localDate"][4:6], r["localDate"][6:8])] +
            [float(r[k]) for k in ("openPrice", "highPrice", "lowPrice", "closePrice")] for r in rows if r["localDate"] <= last]
    if len(bars) < BARS:
        raise RuntimeError("일봉이 %d개뿐이라 %d개 기준으로 계산할 수 없음" % (len(bars), BARS))
    return bars[-BARS:], []


def fetch(code, today, asof=None):
    if code.startswith("."):
        return fetch_us(code, asof)
    # ([날짜, 시가, 고가, 저가, 종가] 목록, 알릴 내용 목록) 을 돌려준다. today 이후 봉은 뺀다
    # 지난 날짜로 계산할 때는 그날부터 오늘까지의 봉도 함께 받아야 하므로 지난 날수만큼 더 받는다
    past = (dt.date.fromisoformat(today) - dt.date.fromisoformat(asof)).days if asof else 0
    count = BARS + 1 + past
    text = get(URL % (quote(code), count)).decode("euc-kr", "replace")
    bars, notes = [], []
    for item in re.findall(r'<item data="([^"]+)"', text):
        d, o, h, l, c = item.split("|")[:5]
        o, h, l, c = float(o), float(h), float(l), float(c)
        if not o:  # 거래정지일은 시가 · 고가 · 저가가 0 으로 온다. 종가로 채운다
            o = h = l = c
        bars.append(["%s-%s-%s" % (d[:4], d[4:6], d[6:8]), o, h, l, c])
    bars = [b for b in bars if b[0] < today and (not asof or b[0] <= asof)][-BARS:]
    if len(bars) < BARS:
        raise RuntimeError("일봉이 %d개뿐이라 %d개 기준으로 계산할 수 없음 (코드 확인 또는 새로 상장한 종목)" % (len(bars), BARS))
    if code[0].isdigit() and bars[-1][0] >= AFTER_MARKET:  # 지수는 애프터마켓이 없어 그대로 쓴다
        reg = regular_bars(code)
        missing = []
        for b in bars:
            if b[0] >= AFTER_MARKET:
                if b[0] in reg:
                    b[1:] = reg[b[0]]
                else:
                    missing.append(b[0])
        if missing:
            notes.append("정규장 시세가 없어 저녁 8시 기준 값을 쓴 날: " + ", ".join(missing))
        c = close_1530(code, bars[-1][0])
        if c is None:
            notes.append("마지막 종가를 네이버 15:30 가격과 대조하지 못함")
        elif c != bars[-1][4]:
            notes.append("마지막 종가가 야후 %s, 네이버 15:30 %s 로 달라 네이버 값을 씀" % (format(bars[-1][4], ",.10g"), format(c, ",.10g")))
            bars[-1][4] = c
            bars[-1][2], bars[-1][3] = max(bars[-1][2], c), min(bars[-1][3], c)
    return bars, notes


def three_lines(bars):
    first, last, n = bars[0][1], bars[-1][4], len(bars)
    hi = max(range(n), key=lambda i: bars[i][2])
    lo = min(range(n), key=lambda i: bars[i][3])
    if hi == lo:
        raise RuntimeError("최고가와 최저가가 같은 날이라 고가-저가 선을 그을 수 없음")
    # 선마다 [시작 봉 번호, 시작 값, 끝 봉 번호, 끝 값]
    s1 = (last - first) / (n - 1)
    s2 = (bars[lo][3] - bars[hi][2]) / (lo - hi)
    line1 = lambda i: first + s1 * i
    line2 = lambda i: bars[hi][2] + s2 * (i - hi)
    # 두 선의 같은 날 값을 평균하면, 만나는 점을 지나고 기울기가 두 선의 평균인 선이 된다
    mid = lambda i: (line1(i) + line2(i)) / 2
    a, b = min(hi, lo), max(hi, lo)
    m0, m1 = a / 2, (n - 1 + b) / 2  # 그리는 구간: 두 선의 시작점 가운데 ~ 끝점 가운데
    slope = (s1 + s2) / 2
    word = lambda v: "상승" if v > 0 else "하락" if v < 0 else "보합"
    cross = (bars[hi][2] - s2 * hi - first) / (s1 - s2) if s1 != s2 else None
    return {
        "first": first, "last": last, "hi": hi, "lo": lo,
        "l1": [0, first, n - 1, last], "l2": [a, line2(a), b, line2(b)], "l3": [m0, mid(m0), m1, mid(m1)],
        "dir1": word(s1), "dir2": word(s2), "dir": word(slope), "slope": slope,
        "cross": [cross, line1(cross)] if cross is not None and 0 <= cross <= n - 1 else None,
    }


def write_svg(path, it):
    # GitHub 에서 바로 보이는 그림. 색은 화면 틀(trend_dashboard_template.html)의 밝은 화면과 같다
    B, n = it["bars"], len(it["bars"])
    W, H, L, R, T, D = 900, 420, 80, 90, 40, 40
    lo = min([b[3] for b in B] + [it["l3"][1], it["l3"][3]])
    hi = max([b[2] for b in B] + [it["l3"][1], it["l3"][3]])
    step = (W - L - R) / n
    x = lambda i: L + step * (i + .5)
    y = lambda v: T + (hi - v) / (hi - lo) * (H - T - D)
    num = lambda v: format(v, ",.0f" if it["code"][0].isdigit() else ",.2f")
    s = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="-apple-system,Apple SD Gothic Neo,sans-serif" font-size="13">' % (W, H),
         '<rect width="100%" height="100%" fill="#fff"/>',
         '<text x="16" y="24" font-size="17" font-weight="700" fill="#191919">%s %s %s</text>' % (html.escape(it["name"]), {"상승": "▲", "하락": "▼"}.get(it["dir"], "–"), it["dir"])]
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        s.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#ececea"/><text x="%d" y="%.1f" text-anchor="end" fill="#666">%s</text>' % (L, W - R, y(v), y(v), L - 6, y(v) + 4, num(v)))
    for i, (d, o, h, l, c) in enumerate(B):
        col = "#d03b3b" if c >= o else "#2a78d6"
        s.append('<path d="M%.1f %.1fV%.1f" stroke="%s"/><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x(i), y(h), y(l), col, x(i) - (step - 2) / 2, y(max(o, c)), step - 2, max(1, abs(y(o) - y(c))), col))
        if i and d[:7] != B[i - 1][0][:7]:
            s.append('<text x="%.1f" y="%d" text-anchor="middle" fill="#666">%d월</text>' % (x(i), H - 12, int(d[5:7])))
    for k, col, w in (("l1", "#a04a00", 2), ("l2", "#6e0f0f", 2), ("l3", "#e600d6", 3)):
        a, p, b, q = it[k]
        s.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%d" stroke-linecap="round"/>' % (x(a), y(p), x(b), y(q), col, w))
    s.append('<text x="%d" y="%.1f" fill="#191919" font-weight="600">%s</text></svg>' % (W - R + 6, y(it["last"]) + 4, num(it["last"])))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(s))


def write_readme(items, made, notes):
    # GitHub 첫 화면. 링크만 열어도 결과가 보이게 표와 그림을 넣는다
    os.makedirs(os.path.join(ROOT, "charts"), exist_ok=True)
    mark = {"상승": "▲ 상승", "하락": "▼ 하락", "보합": "– 보합"}
    out = ["# 3선 추세선", "", "**[대시보드 화면 열기](https://jpangg.github.io/trend-line/)**", "", "전 거래일 종가까지 일봉 %d개 기준, 참고로 %d개 기준도 표시 · **%s 에 갱신**" % (BARS, SHORT, made), "",
           "| 종목 | %d일봉 추세 | %d일봉 추세 | 기준일 | 종가 | 교차선 하루 평균 (%d일봉) | 교차선 하루 평균 (%d일봉) |" % (BARS, SHORT, BARS, SHORT), "|---|---|---|---|---:|---:|---:|"]
    for it in items:
        stock = it["code"][0].isdigit()
        day = lambda t: format(t["slope"], "+,.0f" if stock else "+,.2f") if t else "-"
        s = it["short"]
        out.append("| %s | **%s** | %s | %s | %s | %s | %s |" % (it["name"], mark[it["dir"]], mark[s["dir"]] if s else "-", it["bars"][-1][0],
                   format(it["last"], ",.0f" if stock else ",.2f"), day(it), day(s)))
    if notes:
        out += [""] + ["- 알림: " + x for x in notes]
    out += ["", "분홍색 가운데 교차선이 우상향이면 상승, 우하향이면 하락입니다. 갈색은 첫 봉 시가 → 마지막 봉 종가, 진한 갈색은 최고가와 최저가를 이은 선입니다. 국내 종가는 15:30 정규장, 미국 지수는 현지 날짜와 현지 장 마감 기준입니다. 아래 그림은 %d일봉이고, %d일봉 그림은 대시보드 화면에서 볼 수 있습니다." % (BARS, SHORT), ""]
    for it in items:
        write_svg(os.path.join(ROOT, "charts", it["code"].strip(".") + ".svg"), it)
        out += ["![%s](charts/%s.svg)" % (it["name"], it["code"].strip(".")), ""]
    out += ["시세: 네이버 증권, 야후 파이낸스(주식의 2026-09-14 이후 정규장 값). 지난 흐름을 정리한 것이며 앞으로의 방향을 예측하지 않습니다.", ""]
    with open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def main():
    with open(os.path.join(ROOT, "data", "stock", "종목.csv"), newline="", encoding="utf-8-sig") as f:
        items = [r for r in csv.DictReader(f) if (r.get("코드") or "").strip()]
    now = dt.datetime.now(KST)
    asof = None
    if "--asof" in sys.argv:
        try:
            asof = dt.date.fromisoformat(sys.argv[sys.argv.index("--asof") + 1]).isoformat()
        except (IndexError, ValueError):
            sys.exit("날짜를 2026-06-30 모양으로 적어 주세요.")
        if asof >= now.strftime("%Y-%m-%d") or "--publish" in sys.argv:
            sys.exit("--asof 에는 지난 날짜만 쓸 수 있고, --publish 와 함께 쓸 수 없습니다.")
    out, failed, notes = [], [], []
    for r in items:
        code, name = r["코드"].strip(), (r.get("이름") or r["코드"]).strip()
        try:
            bars, ns = fetch(code, now.strftime("%Y-%m-%d"), asof)
            t = three_lines(bars)
        except (RuntimeError, ValueError, KeyError, IndexError, TypeError) as e:
            failed.append("%s(%s): %s" % (name, code, e))
            continue
        try:
            short = three_lines(bars[-SHORT:])
        except RuntimeError as e:  # 28일봉만 계산할 수 없으면 110일봉은 그대로 보여 준다
            short = None
            ns = ns + ["%d일봉은 %s" % (SHORT, e)]
        notes += ["%s: %s" % (name, x) for x in ns]
        out.append({"code": code, "name": name, "bars": bars, "short": short, **t})
        print("  %s: %s (%s 종가 %s · 교차선 하루 평균 %+.10g · 시가-종가 %s · 고가-저가 %s)" % (
            name, t["dir"], bars[-1][0], format(t["last"], ",.10g"), round(t["slope"], 2), t["dir1"], t["dir2"]) +
            (" | %d일봉 %s %+.10g" % (SHORT, short["dir"], round(short["slope"], 2)) if short else ""))
    for x in notes:
        print("  알림 —", x)
    for x in failed:
        print("  실패 —", x)
    if not out:
        sys.exit("받은 종목이 없어 대시보드를 고치지 않았습니다.")
    state = os.path.join(ROOT, "state.json")
    # 종목마다 마지막 거래일. 지난번과 같으면 새로 끝난 거래일이 없는 것 (주말 · 휴장일 다음 날)
    seen = {it["code"]: it["bars"][-1][0] for it in out}
    seen["일봉 수"] = [BARS, SHORT]  # 기준을 바꾸면 새 거래일이 없어도 다시 만든다
    if "--publish" in sys.argv:
        old = {}
        if os.path.exists(state):
            with open(state, encoding="utf-8") as f:
                old = json.load(f)
        if old == seen and not failed:
            print("새로 끝난 거래일이 없어 그대로 둡니다.")
            return
    data = {"made": now.strftime("%Y-%m-%d %H:%M"), "n": BARS, "short": SHORT, "asof": asof, "items": out, "failed": failed, "notes": notes}
    with open(os.path.join(ROOT, "scripts", "trend_dashboard_template.html"), encoding="utf-8") as f:
        tpl = f.read()
    page = tpl.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
    path = os.path.join(ROOT, "dashboards", "추세선_%s.html" % asof if asof else "추세선.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    print("대시보드를 만들었습니다:", path)
    if "--publish" in sys.argv:
        write_readme(out, now.strftime("%Y-%m-%d %H:%M"), notes + ["받지 못한 종목 " + x for x in failed])
        # GitHub Pages 의 첫 화면. 대시보드와 같은 파일이다
        with open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8") as f:
            f.write(page)
        with open(state, "w", encoding="utf-8") as f:
            json.dump(seen, f, ensure_ascii=False)
        print("갱신함 " + ", ".join("%s %s" % (it["name"], it["dir"]) + (" (%d일봉 %s)" % (SHORT, it["short"]["dir"]) if it["short"] else "") for it in out))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
