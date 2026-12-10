# Anthracycline 終生累積劑量與心臟毒性監測系統

本專案為針對 Anthracyclines 類化療藥物所設計的**臨床決策輔助系統（CDSS）**，用於跨療程、跨等效藥物追蹤病患終生累積劑量，落實四級心臟毒性風險分層、開藥前非破壞性試算與超標安全阻擋，協助醫療團隊及早安排心臟超音波監測並預防不可逆心臟毒性。

---

## 臨床規則與參考依據

### 1. 監測藥品與等效換算係數
參考台北榮總「需累計終生劑量之藥品清單」，收錄具心臟毒性且可換算為 Doxorubicin 等效劑量的 5 種藥物（肺毒性與神經毒性藥品不納入心毒性加總），等效係數採 **BC Cancer / eviQ** 臨床用藥安全指引並儲存在資料庫 `drug_rules` 表中以便維護：

| 藥品代碼 | 藥品學名 | Doxorubicin 等效係數 | 標準終生累積上限 |
| :--- | :--- | :---: | :---: |
| `DOX` | Doxorubicin | 1.00 | 550 mg/m² |
| `EPI` | Epirubicin | 0.67 | 550 mg/m²（換算後） |
| `DAU` | Daunorubicin | 0.50 | 550 mg/m²（換算後） |
| `IDA` | Idarubicin | 5.00 | 550 mg/m²（換算後） |
| `MIT` | Mitoxantrone | 10.00 | 550 mg/m²（換算後） |

### 2. 四級風險分層與臨床監測路徑

| 風險等級 | 預設劑量區間（未滿 70 歲） | 70 歲（含）以上區間 | 系統處置與臨床建議 |
| :--- | :--- | :--- | :--- |
| **SAFE（低風險）** | 未滿 250 mg/m² | 未滿 250 mg/m² | 依常規療程監測心臟功能與體位紀錄 |
| **MODERATE（中度警戒）** | 250 – 399.9 mg/m² | 250 – 399.9 mg/m² | 無症狀亦建議安排心臟超音波（評估 **LVEF** 及 **GLS**），確認早期心肌收縮變化 |
| **HIGH（高風險門檻）** | 400 – 549.9 mg/m² | 400 – 449.9 mg/m² | 後續每增加 **50 mg/m²**（或每 1–2 療程）重評心超，評估減量、換藥或併用 **Dexrazoxane**（仍允許給藥） |
| **CRITICAL（達終生上限）** | 550 mg/m² 以上 | 450 mg/m² 以上 | API 預設阻擋寫入（`HTTP 409`），須經醫師評估並勾選 `force_override` 方可給藥 |

### 3. 多層級動態門檻優先權（`ChainMap`）
系統透過 `collections.ChainMap` 由高至低自動解析每位病患適用的上限標準：

`病人個別風險覆寫（如曾接受胸部放療調降至 250 mg/m²）` → `高齡規則（依仿單 70 歲以上自動限縮至 450 mg/m²）` → `院內藥物規則` → `榮總預設標準（550 mg/m²）`

---

## 系統架構與工程實踐亮點

* **純 Python 臨床領域核心（`src/anthracycline_monitor/domain/`）**
  * **自定義異常階層（`exceptions.py`）**：將臨床錯誤分流為 `InvalidClinicalValueError`、`MissingBSAError`、`DoseLimitExceededError` 等，於 FastAPI Router 精準對應 `HTTP 400 / 404 / 409`。
  * **抽象基底類別（`calculators.py`）**：以 `ABC` 與 `@abstractmethod` 定義 `BaseBSACalculator` 契約，實作 `MostellerCalculator` 與 `DuBoisCalculator` 兩種體表面積公式。
  * **不可變紀錄與 Dunder Methods（`dose_profile.py`）**：以 `namedtuple` 封裝 `DoseRecord`，並在 `CumulativeDoseProfile` 實作 `__add__`、`__len__`、`__str__`、`__repr__`、`__eq__`，開藥前試算可直接以 `projected = current_profile + planned_dose` 產出預測結果且不污染歷史資料。
  * **高效標準容器（`risk_policy.py`）**：結合 `ChainMap`（多層門檻）、`Counter`（儀表板四級人數統計）與 `defaultdict`（依病人分組給藥歷程）。
  * **稽核計時裝飾器（`decorators.py`）**：使用 `@wraps(func)` 與 Python 3.12 泛型語法實作 `@audit_clinical_calc`，解耦臨床算式與稽核日誌。
* **後端 API 與資料層（FastAPI + SQLAlchemy + Pydantic）**
  * 建置 4 張正規化 SQLite 資料表（`patients`、`body_measurements`、`drug_rules`、`administrations`）。
  * 全面使用 Pydantic 強制正數驗證（`gt=0`）與 `Depends(get_db)` 依賴注入。
* **前端操作介面（Streamlit）**
  * 提供 5 大臨床功能分頁，並統一透過 `api_client.py` 呼叫後端 API，前後端完全解耦。
* **測試與程式碼品質（pytest + Ruff + uv）**
  * 以 `pytest`（`fixture`、`parametrize`、`raises`）搭配隔離暫存資料庫驗證領域邏輯與 API 端點，並以 `Ruff` 維持零警告與統一排版。

---

## 專案目錄結構

```text
anthracycline_monitor/
├── pyproject.toml                 # uv 套件管理、FastAPI 入口、Ruff 與 Pytest 設定
├── uv.lock                        # 鎖定相依版本（確保環境 100% 可重現）
├── app.py                         # Streamlit 五大分頁前端介面
├── tests/
│   ├── test_domain.py             # domain/ 純 Python 臨床核心單元測試
│   └── test_api.py                # FastAPI 端點整合測試（隔離暫存 SQLite）
└── src/
    └── anthracycline_monitor/
        ├── __init__.py            # 控管套件公開匯出介面 (__all__)
        ├── domain/                # 臨床領域核心（exceptions / calculators / dose_profile / risk_policy / decorators）
        ├── database.py            # SQLite 連線與 get_db 依賴注入
        ├── models.py              # SQLAlchemy 4 張 ORM 資料表
        ├── schemas.py             # Pydantic 輸入驗證與輸出結構
        ├── data_loader.py         # 一鍵初始化 5 種藥物規則與 6 位臨床 Demo 個案
        ├── services/
        │   └── monitor_service.py # 串接資料庫與 domain/ 的應用服務層
        ├── routers/
        │   └── monitor.py         # FastAPI 路由與異常轉 HTTP 狀態碼
        ├── api_client.py          # Streamlit 專用 HTTP Client
        └── main.py                # FastAPI 應用程式主入口
```

---

## 快速啟動指南

### 1. 重建可重現環境

```bash
uv sync --locked
```

### 2. 初始化臨床模擬資料庫（產生 `anthracycline.db`）

```bash
uv run python -m anthracycline_monitor.data_loader
```

### 3. 啟動後端與前端（需開啟兩個終端機視窗）

**終端機 1 — 啟動 FastAPI 後端**（互動文件：`http://127.0.0.1:8000/docs`）：

```bash
uv run fastapi run
```

**終端機 2 — 啟動 Streamlit 前端**（操作介面：`http://localhost:8501`）：

```bash
uv run streamlit run app.py
```

---

## 內建 Demo 臨床測試個案導覽

執行 `data_loader` 後會自動建立以下 6 位涵蓋所有風險情境的個案，方便快速展示系統功能：

| 病人編號 | 姓名 / 年齡 | 風險等級 | 設計展示情境 |
| :---: | :--- | :---: | :--- |
| `P001` | 林雅婷（52 歲） | `MODERATE` | 累積約 253.6 mg/m²，剛跨過 250 警戒線，觸發心超（LVEF / GLS）建議；可於 Tab 4 將年齡改為 70 歲測試上限即時收緊 |
| `P002` | 陳建宏（64 歲） | `HIGH` | 累積約 484.0 mg/m²，觸發每 +50 mg/m² 重評心超與 Dexrazoxane 建議；於 Tab 3 試算 130 mg DOX 會觸發超標阻擋（HTTP 409） |
| `P003` | 張淑芬（58 歲） | `CRITICAL` | Doxorubicin 與 Epirubicin 混用換算後達 558.7 mg/m²，超過 550 終生上限 |
| `P004` | 王志明（45 歲） | `HIGH` | 曾接受胸部放療，透過 `ChainMap` 個人化下修上限至 250 mg/m²，且體位量測距今 65 天（觸發體位過期警告） |
| `P005` | 劉明哲（62 歲） | `SAFE` | 新收案尚未登錄身高體重，可展示 `MissingBSAError`（HTTP 400）防呆，並於 Tab 4 以 DuBois 公式補登 BSA |
| `P006` | 吳秀蘭（74 歲） | `HIGH` | 70 歲以上高齡患者，系統自動套用 450 mg/m² 上限，模擬再給藥即觸發超標阻擋 |

---

## 自動化測試與程式碼品質檢查

```bash
# 執行全部單元測試與 API 整合測試
uv run pytest -v

# 執行 Ruff 靜態健檢與格式檢查
uv run ruff check .
uv run ruff format --check .
```