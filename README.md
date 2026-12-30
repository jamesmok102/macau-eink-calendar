# 澳門特別行政區公眾假期電子紙月曆（reTerminal E1001）

專為 **Seeed Studio reTerminal E1001**（7.5 吋黑白電子紙 `800×480`）打造的零伺服器自動更新澳門月曆，透過 **GitHub Actions + GitHub Pages** 每天澳門時間凌晨 `00:05` 自動重新渲染並發布。

## 排版特色
- **強制性假日（10 天）**：全格純黑填滿＋白字，連續黑塊間保留 `1px` 白色分隔線
- **一般公眾假期（10 天）**：粗黑內框＋粗體字
- **公務員補假（6 天）**：4 級灰階淺灰底色（1-bit 模式自動轉為清晰點陣紋理）
- **豁免上班下午（2 天）**：虛線內框標示
- **個人自訂事件（`events.json`）**：可在預覽頁直接點擊任意日期自由新增單次行程或每年重複紀念日，支援一鍵同步到 GitHub 並自動重繪 E1001 實體圖片
- **自動每日動態**：自動標註「今日」角標、顯示今日假期橫幅或下個澳門公眾假期倒數、本月個人事件與下月預告

## GitHub Pages 線上預覽與啟用步驟

1. 在 GitHub 建立一個新的 **Public** Repository（例如 `macau-eink-calendar`），將本專案 push 到 `main` 分支。
2. 前往 Repository 的 **Settings → Pages**：
   - **Source**：`Deploy from a branch`
   - **Branch**：`main`，資料夾選 `/docs`，點擊 **Save**。
3. 等待約 1–2 分鐘即可開啟預覽網址：
   - **互動式 E1001 外框預覽頁**：`https://<你的GitHub帳號>.github.io/<Repo名稱>/`
   - **SenseCraft Web Content 專用頁（純 800×480）**：`https://<你的GitHub帳號>.github.io/<Repo名稱>/e1001.html`
   - **即時圖片（4 級灰階）**：`https://<你的GitHub帳號>.github.io/<Repo名稱>/calendar.png`
   - **即時圖片（純黑白 1-bit）**：`https://<你的GitHub帳號>.github.io/<Repo名稱>/calendar_1bit.png`
4. 之後每天澳門時間 `00:05`（UTC `16:05`），GitHub Actions 會自動更新圖片；也可以到 **Actions → Auto Update Macau E-Ink Calendar → Run workflow** 手動立即觸發。

## 本機手動生成測試

```bash
pip install -r requirements.txt

# 生成整份 GitHub Pages /docs 圖片與狀態檔
python render_calendar.py --build-site docs

# 模擬指定日期與感測器數值輸出單張圖
python render_calendar.py --date 2027-02-06 --mode gray --temp 21.5 --hum 62 --bat 98 -o test_cny.png
```

## 更新下年度澳門假期
編輯 `holidays_macau.json` 並 commit 到 `main`，手動執行一次 Workflow（或等隔天 `00:05`）即可自動生效。
