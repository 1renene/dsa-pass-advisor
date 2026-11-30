# 《資料結構與演算法》修課通過率顧問（`ds-course-pass-advisor`）

> 適用於 **Google Antigravity Skills** 與 **Claude Skills** 的修課通過率診斷與退選決策顧問 Skill。

---

## 資料夾結構總覽

```text
ds-course-pass-advisor/
├── README.md                       ← 本說明文件（給人類開發者／使用者閱讀）
├── SKILL.md                        ← 核心觸發規則、工作流程與雙模式輸出格式
├── agents/                         ← 四角色代理人詳細指令（按需載入）
│   ├── data-cleaner.md             ← 資料清洗員：範圍驗證、模式與階段判定
│   ├── correlation-runner.md       ← 關聯分析師 & 計算引擎：執行腳本與繪圖
│   ├── academic-advisor.md         ← 學業預警顧問：燈號判定、退選建議與保底規劃
│   └── qa-auditor.md               ← 品質驗證官：輸出前強制核對清單
├── references/                     ← 歷史基準參數（按需載入）
│   └── baseline_stats.json         ← N=96 完課樣本之權重、迴歸係數與分位數
└── scripts/                        ← 確定性計算與繪圖腳本
    └── analyze_and_plot.py         ← 算累積加權分、通過期望值、繪製雙面板落點圖
```

---

## 環境需求

- **Python**：3.9 以上
- **相依套件**：
  ```bash
  pip install numpy matplotlib
  ```

---

## 安裝方式

### Google Antigravity
- **全域生效**：將整個 `ds-course-pass-advisor/` 資料夾放入 `~/.gemini/antigravity/skills/ds-course-pass-advisor/`
- **僅限單一專案**：將資料夾放入 `<workspace>/.agents/skills/ds-course-pass-advisor/`

### Claude（claude.ai / Claude Code）
- 將資料夾放入 `/mnt/skills/user/ds-course-pass-advisor/`，或打包為 `.skill` 檔案上傳。

---

## 使用方式與觸發範例

### 1. 透過 AI 對話觸發
- **模式 A（有個人成績輸入 — 含作業成績）**：
  > 「我這學期資結作業平均大概 85、小考 1 70、期中考 55，這樣會過嗎？」
- **模式 A（未知作業成績 — 僅知小考／期中與出席，自動推估作業表現）**：
  > 「我不知道作業拿幾分，只知道小考 1 65、期中考 52，出席 15 次，這樣有機會過嗎？」
- **模式 B（查詢全學期門檻／退選標準）**：
  > 「請問資料結構與演算法這門課，期中後大概要累積幾分才安全？什麼時候建議退選？」
- **不觸發情境（排除邊界）**：
  > 「幫我寫一個 Python 的 AVL Tree 實作」→ 不會誤觸發本 Skill，改以一般程式助教方式回答。

### 2. 單獨測試計算與繪圖腳本
```bash
# 含作業整體平均
python3 scripts/analyze_and_plot.py \
  --scores '{"hw":85,"q1":70,"mid":55}' \
  --out student_position.png

# 未知作業成績（自動依考試與出席關聯推估作業表現）
python3 scripts/analyze_and_plot.py \
  --scores '{"q1":65,"mid":52,"att":15}' \
  --att-is-count \
  --out student_position.png
```

若 `att` 傳入出席次數（`0~16`）或 `lc` 傳入完成題數（`0~5+`），可加上對應旗標：
```bash
python3 scripts/analyze_and_plot.py \
  --scores '{"hw1":90,"hw2":85,"q1":70,"mid":65,"q2":72,"hw3":88,"hw4":90,"lc":5,"att":15}' \
  --att-is-count --lc-is-count \
  --out student_position.png
```
