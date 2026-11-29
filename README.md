# 中華民國排球協會 (CTVBA) 公告監測系統

使用 **GitHub Actions** 與 **Python** 定時監控排協 22 個指定分類頁面，每 5 分鐘自動比對新增、修改與刪除公告，並即時發送推播通知。

---

## 專案結構

```
ctvba-monitor/
├── .github/
│   └── workflows/
│       └── monitor.yml       # GitHub Actions 5分鐘排程設定檔
├── data/
│   └── history.json          # 歷史公告底稿資料庫 (Actions 自動維護)
├── monitor.py                # 核心爬蟲、比對與通知腳本
├── requirements.txt          # Python 依賴清單
└── README.md                 # 說明文件
```

---

## 部署與使用步驟

### 第一步：在 GitHub 建立 Repository
1. 登入 [GitHub](https://github.com/)，點擊右上角 **「New repository」**。
2. 填入 Repository 名稱（如 `ctvba-monitor`）。
3. 可設為 **Public**（公開，免費額度無上限）或 **Private**（私有，每月 2000 分鐘免費額度）。
4. 點擊 **Create repository**。

---

### 第二步：上傳專案檔案
你可以使用 Git 指令推送，或直接在 GitHub 網頁上傳：

**方式 A：使用 Git 指令推送（推薦）**
在本地 `ctvba-monitor` 目錄下開啟終端機（PowerShell / Bash）：
```bash
git init
git add .
git commit -m "feat: 初次建立排協公告監測系統"
git branch -M main
git remote add origin https://github.com/<你的GitHub帳號>/ctvba-monitor.git
git push -u origin main
```

**方式 B：網頁直接上傳**
在剛建好的倉庫頁面，點擊 **「uploading an existing file」**，將本專案目錄中的檔案拖曳上傳即可。

---

### 第三步：開啟 GitHub Actions 寫入權限 (關鍵！)
為了讓 GitHub Actions 能自動更新並保存 `data/history.json` 底稿，請開啟權限：
1. 進入倉庫的 **Settings** ➔ 左側選單點選 **Actions** ➔ **General**。
2. 滑動到下方 **Workflow permissions**：
3. 勾選 **「Read and write permissions」**。
4. 勾選 **「Allow GitHub Actions to create and approve pull requests」**。
5. 點擊 **Save**。

---

### 第四步：設定推播通知 Secrets（選用）
進入倉庫的 **Settings** ➔ **Secrets and variables** ➔ **Actions** ➔ 點擊 **「New repository secret」**：

你可以根據自己常用的管道填寫（支援同時發送多種）：

| Secret 名稱 | 說明 | 範例 / 取得方式 |
| :--- | :--- | :--- |
| `DISCORD_WEBHOOK_URL` | Discord 頻道 Webhook 網址（最推薦，最簡單） | 伺服器頻道設定 ➔ 整合 ➔ Webhook |
| `GMAIL_USER` | 發送通知的 Gmail 帳號 | 例如：`yourname@gmail.com` |
| `GMAIL_APP_PASSWORD` | Gmail 16 位「應用程式密碼」 | Google 帳戶 ➔ 安全性 ➔ 兩步驟驗證 ➔ 應用程式密碼 |
| `NOTIFY_EMAIL` | 接收通知的 Email（若未填則預設寄到 GMAIL_USER） | 例如：`960523er@gmail.com` |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot Token | 向 `@BotFather` 申請 |
| `TELEGRAM_CHAT_ID` | Telegram 接收者的 Chat ID | 向 `@userinfobot` 取得 |
| `LINE_CHANNEL_ACCESS_TOKEN` | LINE Messaging API Channel Token | LINE Developers 控制台 |
| `LINE_USER_ID` | LINE User ID | LINE Developers 控制台 |

---

### 第五步：手動測試與驗證
1. 點擊倉庫上方的 **Actions** 標籤頁。
2. 左側點擊 **「中華民國排球協會公告監測」** 工作流。
3. 點擊右側的 **「Run workflow」** ➔ 點擊綠色按鈕立即執行。
4. 幾秒後工作流會打勾（綠色），代表測試成功！
5. 之後 GitHub Actions 將會自動每 5 分鐘定期執行。
