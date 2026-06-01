import requests
from bs4 import BeautifulSoup
from datetime import date, datetime
import time
import re
import os

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

RUNNER_PLAZA_URL = "http://www.taipeimarathon.org.tw/contest.aspx"

def get_region(text):
    text = (text or "").replace("台", "臺")
    if any(x in text for x in ["臺北", "新北", "基隆", "桃園", "新竹", "苗栗", "宜蘭"]): return "北"
    if any(x in text for x in ["臺中", "彰化", "南投", "雲林", "嘉義"]): return "中"
    if any(x in text for x in ["臺南", "高雄", "屏東", "澎湖"]): return "南"
    if any(x in text for x in ["花蓮", "臺東"]): return "東"
    if any(x in text for x in ["金門", "馬祖", "連江"]): return "離島"
    return "其他"

def clean_text(s):
    return re.sub(r"\s+", " ", s or "").strip()

def parse_race_date(text):
    patterns = [
        r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})",
        r"(\d{3})[/-](\d{1,2})[/-](\d{1,2})",
        r"(\d{4})年(\d{1,2})月(\d{1,2})日",
        r"(\d{3})年(\d{1,2})月(\d{1,2})日",
    ]

    for p in patterns:
        m = re.search(p, text)
        if m:
            y, mo, d = map(int, m.groups())

            # 民國年轉西元，例如 115/06/01 -> 2026/06/01
            if y < 1911:
                y += 1911

            try:
                return date(y, mo, d)
            except:
                return None

    return None

def send_telegram(msg):
    api = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    data = {
        "chat_id": CHAT_ID,
        "text": msg,
        "disable_web_page_preview": False
    }

    try:
        r = requests.post(api, data=data, timeout=20)
        print("✅ 發送成功" if r.status_code == 200 else f"❌ Telegram失敗：{r.text}")
    except Exception as e:
        print(f"❌ Telegram錯誤：{e}")

def crawl_runner_plaza():
    print("開始抓跑者廣場...")

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept-Language": "zh-TW,zh;q=0.9"
    }

    r = requests.get(RUNNER_PLAZA_URL, headers=headers, timeout=25)
    print("跑者廣場 HTTP:", r.status_code)

    if r.status_code != 200:
        raise Exception(f"跑者廣場 HTTP {r.status_code}")

    r.encoding = r.apparent_encoding or "utf-8"

    soup = BeautifulSoup(r.text, "html.parser")
    rows = soup.find_all("tr")

    today = date.today()
    races = []

    for row in rows:
        cols = [clean_text(c.get_text(" ", strip=True)) for c in row.find_all(["td", "th"])]

        if len(cols) < 3:
            continue

        line = " ".join(cols)

        if not any(k in line for k in ["馬拉松", "路跑", "半程", "半馬", "健走", "公益", "越野", "接力"]):
            continue

        if any(k in line for k in ["賽事名稱", "活動名稱", "日期", "地點"]):
            continue

        race_date = parse_race_date(line)

        # 有日期：只留今天以後
        # 沒日期：先保留，避免老網站格式怪被誤殺
        if race_date:
            if race_date < today:
                continue
            race_date_text = race_date.strftime("%Y-%m-%d")
        else:
            race_date_text = "日期詳官網"

        links = row.find_all("a", href=True)
        race_url = RUNNER_PLAZA_URL

        if links:
            href = links[0]["href"]
            if href.startswith("http"):
                race_url = href
            else:
                race_url = "http://www.taipeimarathon.org.tw/" + href.lstrip("/")

        name = max(cols, key=len)

        deadline = "詳官網"
        for c in cols:
            if "截止" in c or "報名" in c:
                deadline = c[:50]

        races.append({
            "date": race_date_text,
            "name": name[:80],
            "location": line[:80],
            "region": get_region(line),
            "deadline": deadline,
            "url": race_url
        })

    clean = []
    seen = set()

    for r in races:
        key = r["date"] + r["name"]
        if key not in seen:
            seen.add(key)
            clean.append(r)

    clean.sort(key=lambda x: x["date"])

    print(f"跑者廣場抓到未來賽事 {len(clean)} 場")
    return clean

def split_msg(msg, limit=3500):
    parts = []

    while len(msg) > limit:
        cut = msg.rfind("\n", 0, limit)
        if cut == -1:
            cut = limit

        parts.append(msg[:cut])
        msg = msg[cut:]

    parts.append(msg)
    return parts

def main():
    today_str = date.today().strftime("%Y-%m-%d")

    try:
        races = crawl_runner_plaza()
    except Exception as e:
        send_telegram(f"⚠️ 馬拉松通知Bot失敗\n日期：{today_str}\n原因：{e}")
        return

    if not races:
        send_telegram(f"⚠️ {today_str} 起查無未來賽事。\n資料來源：跑者廣場\n{RUNNER_PLAZA_URL}")
        return

    regions = {"北": [], "中": [], "南": [], "東": [], "離島": [], "其他": []}

    for race in races:
        regions[race["region"]].append(race)

    msg = f"🏃‍♂️ 全台馬拉松快報\n"
    msg += f"查詢日：{today_str}\n"
    msg += f"資料來源：跑者廣場\n"
    msg += f"只顯示今天以後賽事\n"
    msg += f"共 {len(races)} 場\n\n"

    for region, items in regions.items():
        if not items:
            continue

        msg += f"【{region}部】\n"

        for r in items:
            msg += f"{r['date']}｜{r['name']}\n"
            msg += f"截止：{r['deadline']}\n"
            msg += f"{r['url']}\n\n"

    for part in split_msg(msg):
        send_telegram(part)
        time.sleep(1)

    print(f"完成，只送出今天以後賽事，共 {len(races)} 場")

if __name__ == "__main__":
    main()
