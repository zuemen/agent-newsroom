"""Small text helpers: URL normalization, RSS summary cleanup, language detection. Stdlib only."""
from __future__ import annotations

import datetime as dt
import html
import re
import urllib.parse

TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|ref)$", re.I)
CJK = re.compile(r"[一-鿿]")
# boilerplate tails that RSS feeds append to summaries
BOILERPLATE = [r"The post .{0,200}? appeared first on .{0,80}?\.?$", r"\[?…\]?\s*$",
               r"(Continue|Read) (reading|more).{0,40}$"]
SUMMARY_MAX = 600

# Simplified -> Traditional Chinese, single characters common in finance news, so a
# keyword written one way still matches text written the other way. Extend as needed.
_PAIRS = ("币幣稳穩链鏈块塊监監规規资資产產银銀结結证證数數为為务務发發与與国國际際场場机機构構权權"
          "应應业業执執会會员員税稅贷貸汇匯兑兌实實现現网網络絡这這个個们們时時间間进進对對说說开開"
          "关關联聯备備储儲报報项項协協议議条條领領导導总總统統财財经經济濟贸貿纳納达達韩韓欧歐华華"
          "东東亚亞户戶账賬转轉让讓签簽认認质質预預测測创創试試点點许許虚虛拟擬钱錢托託价價额額长長"
          "线線众眾筹籌买買卖賣盘盤险險隐隱验驗凭憑据據码碼电電讯訊云雲区區广廣义義兴興举舉传傳体體"
          "债債偿償则則动動单單变變号號启啟团團处處复復学學审審宪憲将將层層属屬带帶库庫张張强強录錄"
          "态態战戰扩擴护護担擔择擇换換损損断斷无無显顯标標样樣检檢极極气氣没沒满滿热熱状狀独獨环環"
          "确確离離种種积積竞競简簡类類紧緊约約级級组組终終维維综綜续續职職获獲营營补補视視计計订訂"
          "论論设設访訪评評识識诉訴译譯询詢该該详詳语語请請读讀调調谈談负負责責货貨购購费費贵貴"
          "赚賺趋趨车車软軟较較输輸过過运運还還违違连連适適选選释釋针針铁鐵销銷锁鎖错錯键鍵门門问問"
          "队隊阶階陆陸随隨难難页頁顶頂顺順须須频頻题題风風飞飛驱驅龙龍黄黃齐齊着著")
S2T = str.maketrans(_PAIRS[0::2], _PAIRS[1::2])


def to_trad(s: str) -> str:
    return s.translate(S2T)


def normalize_url(url: str) -> str:
    """Dedupe key: lowercase scheme/host, drop tracking params, fragment and trailing slash."""
    p = urllib.parse.urlsplit(url.strip())
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)]
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"),
                                    urllib.parse.urlencode(query), ""))


def clean_summary(raw: str, title: str = "") -> str:
    """RSS summary -> plain text. Returns "" when the summary only repeats the title."""
    # unescape first, then strip tags: the other order turns &lt;script&gt; into a real tag
    t = re.sub(r"<[^>]+>", " ", html.unescape(raw or ""))
    t = re.sub(r"\s+", " ", t).strip()
    for pat in BOILERPLATE:
        t = re.sub(pat, "", t, flags=re.I).strip()
    if title:
        tl = re.sub(r"\W+", "", title.lower())
        if not t or re.sub(r"\W+", "", t.lower()).startswith(tl[: max(20, len(tl) - 5)]):
            return ""
    if len(t) > SUMMARY_MAX:
        cut = t[:SUMMARY_MAX]
        end = max(cut.rfind(x) for x in ("。", "！", "？", ". ", "! ", "? "))
        t = cut[: end + 1] if end > SUMMARY_MAX // 2 else cut.rstrip() + "…"
    return t


def detect_lang(title: str) -> str:
    return "zh" if CJK.search(title) else "en"


def utc_iso(when: dt.datetime) -> str:
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(text: str) -> str:
    text = re.sub(r"[^\w一-鿿]+", "-", text.lower()).strip("-")
    return text[:60] or "story"


def size(text: str) -> int:
    """Length without whitespace (works for both CJK and Latin text)."""
    return len(re.sub(r"\s+", "", str(text)))
