import os
import re
import json
import time
import smtplib
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from requests.adapters import HTTPAdapter

# ==========================================
# 監控分類網址與設定（完整 22 個指定頁面）
# ==========================================
CATEGORIES = [
    # 1. 協會章程與組織架構（單頁型）
    {"名稱": "協會簡介", "網址": "https://www.ctvba.org.tw/article/1/協會簡介"},
    {"名稱": "協會組織", "網址": "https://www.ctvba.org.tw/article/2/協會組織"},
    {"名稱": "幹事部組織", "網址": "https://www.ctvba.org.tw/article/3/幹事部組織"},
    {"名稱": "縣市委員會", "網址": "https://www.ctvba.org.tw/article/4/縣市委員會"},

    # 2. 專項委員會與財務公開（列表型）
    {"名稱": "專項委員會", "網址": "https://www.ctvba.org.tw/article/front/itemsNews"},
    {"名稱": "財務專區", "網址": "https://www.ctvba.org.tw/article/front/finance"},

    # 3. 排球規則規章（單頁型）
    {"名稱": "室內排球規則", "網址": "https://www.ctvba.org.tw/article/5/室內排球規則"},
    {"名稱": "沙灘排球規則", "網址": "https://www.ctvba.org.tw/article/6/沙灘排球規則"},
    {"名稱": "國小排球規則", "網址": "https://www.ctvba.org.tw/article/7/國小排球規則"},

    # 4. 賽事資訊與核心公告（列表型）
    {"名稱": "國際賽事", "網址": "https://www.ctvba.org.tw/article/front/outGame"},
    {"名稱": "國內賽事", "網址": "https://www.ctvba.org.tw/article/front/inGame"},
    {"名稱": "教練與裁判", "網址": "https://www.ctvba.org.tw/article/front/coachNews"},
    {"名稱": "協會公告", "網址": "https://www.ctvba.org.tw/article/front/announce"},
    {"名稱": "性騷擾申訴", "網址": "https://www.ctvba.org.tw/article/front/sexual"},

    # 5. 新聞影音與公眾專區
    {"名稱": "新聞專區", "網址": "https://www.ctvba.org.tw/article/front/hotnews"},
    {"名稱": "賽事直播", "網址": "https://www.ctvba.org.tw/article/front/live"},
    {"名稱": "賽事照片", "網址": "https://www.ctvba.org.tw/album"},
    {"名稱": "歷史影片", "網址": "https://www.ctvba.org.tw/article/front/history"},
    {"名稱": "表單下載", "網址": "https://www.ctvba.org.tw/article/front/form"},
    {"名稱": "留言板", "網址": "https://www.ctvba.org.tw/msgboard"},

    # 6. 資訊系統與名單
    {"名稱": "資訊系統", "網址": "https://www.sportsstream.idv.tw/CTVBA"},
    {"名稱": "學校球隊登錄名單", "網址": "https://www.sportsstream.idv.tw/CTVBA/School/List"}
]

PAGES_TO_CHECK = 999 # 不限制頁數，自動爬取各分類所有分頁直到末頁
ITEMS_PER_PAGE = 30
MAX_WORKERS = 12
DATA_FILE = os.path.join(os.path.dirname(__file__), "data", "history.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}

def create_session() -> requests.Session:
    """建立帶有連線池的 Session，加速大量內頁請求"""
    session = requests.Session()
    session.headers.update(HEADERS)
    adapter = HTTPAdapter(pool_connections=MAX_WORKERS + 2, pool_maxsize=MAX_WORKERS + 2)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session

def clean_noise(text: str) -> str:
    """清理文字雜訊"""
    if not text:
        return ""
    text = re.sub(r'略過導覽功能|顯示圖片|\d+:\d+\s*\/\s*\d+:\d+:\d+|•\s*\d+\s*\/\s*\d+\s*TW|•\s*開場', '', text)
    return re.sub(r'\s+', ' ', text).strip()

def safe_fetch(session: requests.Session, url: str, max_retries: int = 3) -> str:
    """安全請求網頁，具備重試機制"""
    for attempt in range(max_retries):
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code == 200:
                resp.encoding = "utf-8"
                return resp.text
        except Exception as e:
            if attempt == max_retries - 1:
                print(f"⚠️ 連線失敗 ({url}): {e}")
        time.sleep(0.5 * (attempt + 1))
    return ""

def fetch_detail_modified_date(session: requests.Session, url: str) -> tuple:
    """深入單篇公告頁面抓取「修改日期」"""
    html = safe_fetch(session, url, max_retries=2)
    if not html:
        return url, None
    match = re.search(r'修改日期[：:]\s*([0-9\/\-\:\s]+)', html, re.I)
    mod_date = match.group(1).strip() if match else ""
    return url, mod_date

def parse_page(html: str, page_url: str, category_name: str) -> dict:
    """解析網頁中的公告項目"""
    results = {}
    if not html:
        return results

    # 1. 協會章程與單頁型文章 (/article/[1-7]/)
    if re.search(r'/article/[1-7]/', page_url):
        date_match = re.search(r'修改日期[：:]\s*([0-9\/\-\:\s]+)', html, re.I)
        title_match = re.search(r'<p\s+class="title">([\s\S]*?)</p>', html, re.I) or re.search(r'<title>([\s\S]*?)</title>', html, re.I)
        
        main_match = re.search(r'<main[^>]*>([\s\S]*?)</main>', html, re.I)
        scope = main_match.group(1) if main_match else html
        attach_match = re.search(r'<a\s+[^>]*href=[\'"][^\'"]*/files/[^\'"]*[\'"][^>]*>([\s\S]*?)</a>', scope, re.I)
        attach_str = f" (附件: {re.sub(r'<[^>]+>', '', attach_match.group(1)).strip()})" if attach_match else ""

        title = (re.sub(r'<[^>]+>', '', title_match.group(1)).strip() if title_match else "章程專頁") + attach_str
        title = title.replace(" - 中華民國排球協會", "").strip()
        mod_date = date_match.group(1).strip() if date_match else ""
        results[page_url] = {"標題": title, "日期": mod_date, "修改日期": mod_date}
        return results

    # 2. 列表型網頁：提取 <main> 範圍
    main_match = re.search(r'<main[^>]*>([\s\S]*?)</main>', html, re.I)
    if main_match:
        scope = main_match.group(1)
    else:
        scope = re.sub(r'<header[\s\S]*?</header>|<footer[\s\S]*?</footer>', '', html, flags=re.I)

    # 2.1 表格解析 (<tbody>)
    tbody_match = re.search(r'<tbody>([\s\S]*?)</tbody>', scope, re.I)
    table_scope = tbody_match.group(1) if tbody_match else scope

    for tr in re.findall(r'<tr[^>]*>([\s\S]*?)</tr>', table_scope, re.I):
        a_match = re.search(r'<a\s+[^>]*href=[\'"]([^\'"]*)[\'"][^>]*>([\s\S]*?)</a>', tr, re.I)
        if not a_match:
            continue
        full_url = a_match.group(1).strip()
        if not full_url.startswith("http"):
            root = "https://www.sportsstream.idv.tw" if page_url.startswith("https://www.sportsstream.idv.tw") else "https://www.ctvba.org.tw"
            full_url = root + ("" if full_url.startswith("/") else "/") + full_url

        raw_title = a_match.group(2)
        title = clean_noise(re.sub(r'<[^>]+>', '', raw_title))

        if "${" in title or "assignment_returned" in title or full_url.endswith("/article/front/form") or len(title) < 2:
            continue

        date_match = re.search(r'(20\d{2}[\/\-]\d{1,2}[\/\-]\d{1,2})', tr)
        date = date_match.group(1) if date_match else ""

        results[full_url] = {"標題": title, "日期": date}

    # 2.2 卡片型列表 (若未抓出表格)
    if not results:
        for card_match in re.finditer(r'<a\s+[^>]*href=[\'"]([^\'"]*/article/\d+[^\'"]*)[\'"][^>]*>([\s\S]*?)</a>', scope, re.I):
            full_url = card_match.group(1).strip()
            if not full_url.startswith("http"):
                full_url = "https://www.ctvba.org.tw" + ("" if full_url.startswith("/") else "/") + full_url
            inner = card_match.group(2)
            title = re.sub(r'<span\s+class="secondary-content"[\s\S]*?</span>|<img[^>]*>|<[^>]+>', '', inner, flags=re.I)
            title = clean_noise(title)

            if "${" in title or "assignment_returned" in title or full_url.endswith("/article/front/form") or len(title) < 2 or title in ["查看更多", "專項委員會"]:
                continue

            date_match = re.search(r'(20\d{2}[\/\-]\d{1,2}[\/\-]\d{1,2})', inner)
            date = date_match.group(1) if date_match else ""
            if full_url not in results:
                results[full_url] = {"標題": title, "日期": date}

    # 2.3 靜態單頁兜底 (指紋檢測)
    if not results and "/article/front/" not in page_url:
        fingerprint = len(re.sub(r'\s+', '', scope))
        title = f"{category_name} [狀態碼:{fingerprint}]"
        if "assignment_returned" not in title:
            results[page_url] = {"標題": title, "日期": ""}

    return results

def send_notifications(diff_results: dict):
    """發送所有已設定的通知管道 (GAS 中繼, Email, Discord, Telegram, LINE)"""
    now_str = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
    subject = f"【排球協會】異動通知 ({now_str})"
    text_body, html_body = build_notification_content(diff_results)

    # 1. Google Apps Script 寄信中繼 (免應用程式密碼)
    gas_url = os.environ.get("GAS_WEBHOOK_URL")
    if gas_url:
        try:
            payload = {"subject": subject, "text": text_body, "html": html_body}
            resp = requests.post(gas_url, json=payload, timeout=15)
            if resp.status_code == 200:
                print("📧 已透過 GAS 中繼站發送 Email 通知！")
            else:
                print(f"⚠️ GAS 寄信回應異常 ({resp.status_code}): {resp.text[:200]}")
        except Exception as e:
            print(f"❌ GAS 寄信呼叫失敗: {e}")

    # 2. Email (Gmail SMTP)
    gmail_user = os.environ.get("GMAIL_USER")
    gmail_pass = os.environ.get("GMAIL_APP_PASSWORD")
    notify_email = os.environ.get("NOTIFY_EMAIL", gmail_user)

    if gmail_user and gmail_pass and notify_email:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"排協公告監測 <{gmail_user}>"
            msg["To"] = notify_email
            msg.attach(MIMEText(text_body, "plain", "utf-8"))
            msg.attach(MIMEText(html_body, "html", "utf-8"))

            with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
                server.login(gmail_user, gmail_pass)
                server.sendmail(gmail_user, [notify_email], msg.as_string())
            print(f"📧 已發送 Email 通知至: {notify_email}")
        except Exception as e:
            print(f"❌ Email 發送失敗: {e}")

    # 3. Discord Webhook
    discord_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if discord_url:
        try:
            content_lines = [f"📢 **{subject}**\n"]
            for cat, diff in diff_results.items():
                content_lines.append(f"📁 **分類：【{cat}】**")
                for item in diff["新增清單"]:
                    content_lines.append(f"• 🆕 [{item.get('修改日期') or item.get('日期') or '無日期'}] [{item['標題']}]({item['網址']})")
                for item in diff["修改清單"]:
                    content_lines.append(f"• ✏️ [{item['新標題']}]({item['網址']}) (更新時間: {item.get('新修改日期') or '有變動'})")
                for item in diff["刪除清單"]:
                    content_lines.append(f"• 🗑️ [{item.get('日期') or '無日期'}] {item['標題']}")
                content_lines.append("")
            
            payload = {"content": "\n".join(content_lines)[:2000]}
            requests.post(discord_url, json=payload, timeout=10)
            print("💬 Discord Webhook 通知已送出。")
        except Exception as e:
            print(f"❌ Discord 發送失敗: {e}")

    # 4. Telegram Bot
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat_id:
        try:
            tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            tg_text = f"📢 *{subject}*\n\n" + text_body[:3800]
            requests.post(tg_url, json={"chat_id": tg_chat_id, "text": tg_text}, timeout=10)
            print("📱 Telegram 通知已送出。")
        except Exception as e:
            print(f"❌ Telegram 發送失敗: {e}")

    # 5. LINE Messaging API
    line_token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    line_user_id = os.environ.get("LINE_USER_ID")
    if line_token and line_user_id:
        try:
            line_url = "https://api.line.me/v2/bot/message/push"
            headers = {"Authorization": f"Bearer {line_token}", "Content-Type": "application/json"}
            payload = {
                "to": line_user_id,
                "messages": [{"type": "text", "text": f"{subject}\n\n{text_body[:4000]}"}]
            }
            requests.post(line_url, headers=headers, json=payload, timeout=10)
            print("🟢 LINE Bot 通知已送出。")
        except Exception as e:
            print(f"❌ LINE 發送失敗: {e}")

def build_notification_content(diff_results: dict):
    """組裝信件純文字與 HTML 格式"""
    plain = "您好：\n\n中華民國排球協會官網異動摘要如下：\n\n"
    html = """<div style="font-family: Arial, 'Microsoft JhengHei', sans-serif; font-size: 15px; color: #333; line-height: 1.6;">
    <p>您好：</p>
    <p>中華民國排球協會官網異動摘要如下：</p>"""

    for cat, diff in diff_results.items():
        plain += f"━━━━━━━━━━━━━━━━━━━━\n📂 分類：【{cat}】\n━━━━━━━━━━━━━━━━━━━━\n"
        html += f"""<div style="margin-top: 20px; border-left: 4px solid #1a73e8; padding-left: 12px;">
        <h3 style="margin: 0 0 10px 0; color: #1a73e8;">📂 分類：【{cat}】</h3>"""

        if diff["新增清單"]:
            plain += f"📢 新增公告 ({len(diff['新增清單'])} 則)\n"
            html += f"<p style='margin: 6px 0; font-weight: bold; color: #2e7d32;'>📢 新增公告 ({len(diff['新增清單'])} 則)：</p><ul style='margin: 4px 0 12px 20px; padding: 0;'>"
            for item in diff["新增清單"]:
                safe_url = quote(item["網址"], safe=":/")
                d = item.get("修改日期") or item.get("日期") or "無日期"
                plain += f"• [{d}] {item['標題']}\n  查看內容：{safe_url}\n"
                html += f"""<li style="margin-bottom: 8px;">
                    [{d}] <strong>{item['標題']}</strong><br>
                    👉 <a href="{safe_url}" target="_blank" style="color: #1a73e8; font-weight: bold; text-decoration: underline;">點此查看內容</a>
                </li>"""
            plain += "\n"
            html += "</ul>"

        if diff["修改清單"]:
            plain += f"✏️ 修改/內容更新公告 ({len(diff['修改清單'])} 則)\n"
            html += f"<p style='margin: 6px 0; font-weight: bold; color: #f57c00;'>✏️ 修改/內容更新公告 ({len(diff['修改清單'])} 則)：</p><ul style='margin: 4px 0 12px 20px; padding: 0;'>"
            for item in diff["修改清單"]:
                safe_url = quote(item["網址"], safe=":/")
                time_info_plain = ""
                time_info_html = ""
                if item.get("舊修改日期") != item.get("新修改日期") and item.get("新修改日期"):
                    time_info_plain = f"  內頁修改時間：{item.get('舊修改日期') or '無'} ➔ {item['新修改日期']}\n"
                    time_info_html = f"<br><span style='color: #d84315; font-size: 13px;'>🕒 內頁修改時間：{item.get('舊修改日期') or '無'} ➔ <strong>{item['新修改日期']}</strong></span>"

                if item["舊標題"] != item["新標題"]:
                    plain += f"• 原標題：{item['舊標題']}\n  新標題：{item['新標題']}\n{time_info_plain}  查看內容：{safe_url}\n"
                    html += f"""<li style="margin-bottom: 10px;">
                        原標題：{item['舊標題']}<br>
                        新標題：<strong>{item['新標題']}</strong>{time_info_html}<br>
                        👉 <a href="{safe_url}" target="_blank" style="color: #1a73e8; font-weight: bold; text-decoration: underline;">點此查看內容</a>
                    </li>"""
                else:
                    plain += f"• 標題：{item['新標題']} (內頁已更新)\n{time_info_plain}  查看內容：{safe_url}\n"
                    html += f"""<li style="margin-bottom: 10px;">
                        <strong>{item['新標題']}</strong> <span style="background: #fff3e0; color: #e65100; padding: 1px 6px; border-radius: 4px; font-size: 12px;">內頁已更新</span>{time_info_html}<br>
                        👉 <a href="{safe_url}" target="_blank" style="color: #1a73e8; font-weight: bold; text-decoration: underline;">點此查看內容</a>
                    </li>"""
            plain += "\n"
            html += "</ul>"

        if diff["刪除清單"]:
            plain += f"🗑️ 移除/下架公告 ({len(diff['刪除清單'])} 則)\n"
            html += f"<p style='margin: 6px 0; font-weight: bold; color: #c62828;'>🗑️ 移除/下架公告 ({len(diff['刪除清單'])} 則)：</p><ul style='margin: 4px 0 12px 20px; padding: 0;'>"
            for item in diff["刪除清單"]:
                d = item.get("日期") or "無日期"
                plain += f"• [{d}] {item['標題']}\n"
                html += f"<li style='margin-bottom: 4px;'>[{d}] {item['標題']}</li>"
            plain += "\n"
            html += "</ul>"

        html += "</div>"

    plain += "────────────────────\n排協官網首頁：https://www.ctvba.org.tw/"
    html += """<hr style="border: none; border-top: 1px solid #ddd; margin: 25px 0 15px 0;">
    <p style="font-size: 13px; color: #777;">
      🔗 排協官網首頁：<a href="https://www.ctvba.org.tw/" target="_blank" style="color: #1a73e8;">https://www.ctvba.org.tw/</a>
    </p></div>"""

    return plain, html

def main():
    t_start = time.time()
    print(f"=== [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 開始執行排協公告監測 ===")
    
    history = {}
    is_first_run = not os.path.exists(DATA_FILE)
    if not is_first_run:
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception as e:
            print(f"讀取歷史底稿失敗: {e}，重新初始化。")
            is_first_run = True

    session = create_session()
    current_data = {}
    detail_urls_to_fetch = set()

    # ------------------------------------------
    # 第一階段：爬取 22 個分類列表頁
    # ------------------------------------------
    for cat in CATEGORIES:
        cat_name = cat["名稱"]
        base_url = cat["網址"]
        current_data[cat_name] = {}
        last_first_url = ""

        for page in range(PAGES_TO_CHECK):
            offset = page * ITEMS_PER_PAGE
            page_url = base_url
            if offset > 0:
                if "/article/front/" in base_url:
                    page_url = f"{base_url}/{offset}"
                else:
                    break

            html = safe_fetch(session, page_url)
            if not html:
                continue

            page_items = parse_page(html, page_url, cat_name)
            item_keys = list(page_items.keys())
            item_count = len(item_keys)

            if item_count == 0 and not (cat_name == "新聞專區" and page == 0):
                break
            if item_count > 0 and item_keys[0] == last_first_url:
                break
            if item_count > 0:
                last_first_url = item_keys[0]

            for url, info in page_items.items():
                if url not in current_data[cat_name]:
                    current_data[cat_name][url] = info
                    # 收集需要深入內頁抓取修改日期的文章網址 (排除已經抓過的單頁1~7)
                    if re.search(r'ctvba\.org\.tw/article/\d+/', url) and not re.search(r'/article/[1-7]/', url):
                        detail_urls_to_fetch.add(url)

            time.sleep(0.05)

        print(f"✅ 【{cat_name}】列表爬取完成，共 {len(current_data[cat_name])} 篇/項。")

    # ------------------------------------------
    # 第二階段：並行深入所有公告內頁抓取「修改日期」
    # ------------------------------------------
    print(f"🔍 正在並行深入 {len(detail_urls_to_fetch)} 篇公告內頁檢查「修改日期」...")
    detail_dates = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(fetch_detail_modified_date, session, url): url for url in detail_urls_to_fetch}
        for future in as_completed(futures):
            url, mod_date = future.result()
            detail_dates[url] = mod_date

    # 將抓到的修改日期填入 current_data
    for cat_name, items in current_data.items():
        old_cat_data = history.get(cat_name, {})
        for url, item in items.items():
            if url in detail_dates:
                fetched_mod_date = detail_dates[url]
                if fetched_mod_date is not None:
                    item["修改日期"] = fetched_mod_date
                elif url in old_cat_data and "修改日期" in old_cat_data[url]:
                    # 若本次抓取失敗，沿用舊資料以免誤判
                    item["修改日期"] = old_cat_data[url]["修改日期"]

    # ------------------------------------------
    # 第三階段：比對異動（含標題、上傳日期、內頁修改時間）
    # ------------------------------------------
    diff_results = {}
    total_diff_count = 0
    needs_save_backfill = False

    for cat in CATEGORIES:
        cat_name = cat["名稱"]
        total_cat_items = len(current_data[cat_name])
        old_cat_data = history.get(cat_name)

        if old_cat_data and len(old_cat_data) > 0 and total_cat_items == 0:
            print(f"⚠️ 【{cat_name}】抓取結果異常為 0 篇，啟動安全保護！")
            current_data[cat_name] = old_cat_data
            continue

        if not old_cat_data:
            continue

        new_items = []
        mod_items = []
        del_items = []

        for url, item in current_data[cat_name].items():
            if url not in old_cat_data:
                new_items.append({
                    "網址": url,
                    "標題": item["標題"],
                    "日期": item.get("日期", ""),
                    "修改日期": item.get("修改日期", "")
                })
            else:
                old_item = old_cat_data[url]
                title_changed = old_item["標題"] != item["標題"]
                date_changed = bool(item.get("日期") and old_item.get("日期") != item.get("日期"))
                
                # 檢查內頁「修改日期」是否變化
                has_old_mod_date = "修改日期" in old_item
                new_mod_date = item.get("修改日期", "")
                old_mod_date = old_item.get("修改日期", "")
                
                if not has_old_mod_date and new_mod_date:
                    # 舊底稿尚未收錄過內頁修改時間 -> 靜默補齊底稿，不發誤報信
                    needs_save_backfill = True
                    mod_date_changed = False
                else:
                    mod_date_changed = bool(new_mod_date and old_mod_date != new_mod_date)

                if title_changed or date_changed or mod_date_changed:
                    mod_items.append({
                        "網址": url,
                        "舊標題": old_item["標題"],
                        "新標題": item["標題"],
                        "舊日期": old_item.get("日期", ""),
                        "新日期": item.get("日期", ""),
                        "舊修改日期": old_mod_date,
                        "新修改日期": new_mod_date
                    })

        for url, old_item in old_cat_data.items():
            if url not in current_data[cat_name]:
                del_items.append({"網址": url, "標題": old_item["標題"], "日期": old_item.get("日期", "")})

        if len(del_items) > 5 and len(del_items) >= len(old_cat_data) * 0.8:
            print(f"⚠️ 【{cat_name}】刪除比例異常偏高 ({len(del_items)}/{len(old_cat_data)})，啟動防呆跳過！")
            current_data[cat_name] = old_cat_data
            continue

        if new_items or mod_items or del_items:
            diff_results[cat_name] = {
                "新增清單": new_items,
                "修改清單": mod_items,
                "刪除清單": del_items
            }
            total_diff_count += (len(new_items) + len(mod_items) + len(del_items))

    # 寫入與通知
    if is_first_run:
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(current_data, f, ensure_ascii=False, indent=2)
        print("📌 首次執行建立底稿完成，本次不發送通知。")
    elif total_diff_count > 0:
        print(f"🎉 偵測到 {total_diff_count} 項異動（含內頁時間更新）！準備發送通知...")
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(current_data, f, ensure_ascii=False, indent=2)
        send_notifications(diff_results)
    elif needs_save_backfill:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(current_data, f, ensure_ascii=False, indent=2)
        print("📝 已自動補齊所有公告的「內頁修改時間」至底稿，從下次執行起即開始比對內頁時間！")
    else:
        print("☕ 全部 22 個頁面與 500+ 篇內頁檢查完成，無任何新增、修改或刪除。")

    print(f"=== 排協公告監測執行完畢 (總耗時 {time.time() - t_start:.1f} 秒) ===")

if __name__ == "__main__":
    main()
