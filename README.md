# 712班 英文科段考成績查詢網站

提供家長輸入「學生座號」與「家長聯絡電話」查詢該生英文段考成績（英語段考 80% + 英聽段考 20% = 合併段考成績）。

## 特色

- **前端零明文個資**：`index.html` 內所有學生姓名與成績皆以 `PBKDF2-SHA256`（200,000 次迭代）+ `AES-256-GCM` 加密，原始碼不含任何姓名、電話或成績明文。
- **格式容錯**：座號自動去前導零（`01` → `1`），電話自動忽略 `-` 與空白。
- **雙模驗證**：
  - 靜態部署（GitHub Pages / Cloudflare Pages / Netlify）：自動使用瀏覽器 Web Crypto API 解密驗證。
  - 本機／伺服器執行（`server.py`）：自動切換 `/api/query` 後端驗證，附帶 IP 頻率限制。

## 更新段考成績

```bash
python3 build.py \
  --scores "/路徑/段考成績.xlsx" \
  --info "/路徑/學生基本資料.xlsx" \
  --term "115學年度 第1學期 第2次段考" \
  --exam-title "第二次段考 英文科"
```

## 本機測試伺服器

```bash
python3 server.py --scores "/路徑/段考成績.xlsx" --info "/路徑/學生基本資料.xlsx"
```
