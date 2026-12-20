# Anthracycline 終生累積劑量與心臟毒性監測系統

本專案為針對 Anthracyclines 類化療藥物所設計的**臨床決策輔助系統（CDSS）**，定位為**經由院內 HIS／藥囑系統依藥品代碼篩選（ETL）匯入之專科收案監測平台**。系統提供跨療程、跨等效藥物之終生累積劑量追蹤、四級心臟毒性風險分層、開藥前非破壞性試算、超標安全阻擋、階層式角色權限控管（RBAC）與完整臨床稽核日誌（Audit Log），協助醫療團隊及早安排心臟超音波監測並預防不可逆心臟毒性。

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
| **CRITICAL（達終生上限）** | 550 mg/m² 以上 | 450 mg/m² 以上 | API 預設阻擋寫入（`HTTP 409`），須經醫師評估、勾選 `force_override` 並填寫臨床理由方可給藥 |

### 3. 多層級動態門檻優先權（`ChainMap`）
系統儲存病患**出生年月日（`birth_date`）**並即時計算實歲，透過 `collections.ChainMap` 由高至低自動解析每位病患適用的上限標準：

`病人個別風險覆寫（如曾接受胸部放療調降至 250 mg/m²）` → `高齡規則（實歲滿 70 歲自動限縮至 450 mg/m²）` → `院內藥物規則` → `榮總預設標準（550 mg/m²）`

### 4. 臨床防呆與病歷留存規則
- **開藥前強制核對體位**：開藥頁面（Tab 3）不直接代填身高體重數值，改以**綁定病患之強制確認勾選框**要求醫師開單前至 Tab 4 親自核對最新體位紀錄，切換病人即自動重置。
- **補登與防重複檢核**：正式給藥限制**超過 7 天禁止回溯補登**、**同日同藥品禁止重複開單**；若未登錄 BSA 則以 `HTTP 400` 阻擋試算與開藥，超過 30 天未量測則顯示體位時效警告。
- **超標覆寫留痕**：觸發 `HTTP 409` 阻擋時，僅允許於勾選強制覆寫並填寫臨床理由（`override_reason`）後寫入，同時寫入稽核日誌。
- **軟作廢機制（Soft Void）**：誤開或取消之化療紀錄採標記 `VOIDED`（須填寫 `void_reason`），作廢後即時自累積劑量與趨勢圖剔除，但歷程明細表仍保留灰字刪除線軌跡供查核。
- **病歷不可毀損原則**：
  - 體位量測（`body_measurements`）採追加留存（Append-Only），不提供刪除，若誤植可重新登錄覆寫最新計算基準，且不限補登天數。
  - 已有歷史給藥紀錄之病人禁止刪除（`HTTP 409`），僅允許刪除尚無給藥史之誤建檔案。

---

## 帳號權限與安全稽核（SSO + 階層式 RBAC）

- **院內單一登入與工作階段防護**：透過 FastAPI 登入頁核發 `HttpOnly` Cookie（`cdss_session`）與 Bearer Token，前端內建 `bfcache` 防護防止登出後按瀏覽器上一頁還原快取畫面；變更密碼或由管理員重設密碼時會自動撤銷舊工作階段。
- **階層式角色權限（Hierarchical RBAC）**：

| 角色代碼 | 示範帳號 | 角色定位 | 權限範圍 |
| :--- | :--- | :--- | :--- |
| `admin` | `admin_sys` | 資訊系統管理員 | **全系統權限**：完整繼承臨床檢視與操作權限（利於排查臨床異常），並獨享「新增院內藥物規則」、「檢視／匯出稽核日誌」與「重設員工密碼」 |
| `physician` | `dr_chen` | 腫瘤內科主治醫師 | **臨床業務權限**：風險總覽、病人歷程、開藥試算與寫入、體位與病人維護、給藥作廢；存取系統管理端點回傳 `HTTP 403` |

- **交易式稽核日誌（`audit_logs`）**：所有高風險臨床異動與資安事件皆與主業務於**同一個資料庫交易**寫入（若業務失敗或遭 409 阻擋則一併回滾），涵蓋 `ADMIN_OVERRIDE_CREATED`、`ADMIN_VOIDED`、`PATIENT_LIMIT_UPDATED`、`PATIENT_DELETED`、`DRUG_CREATED`、`PASSWORD_CHANGED`、`PASSWORD_RESET_BY_ADMIN`，並支援依事件類型／帳號篩選與 **UTF-8-SIG CSV 匯出**。

---

## 前端五大功能分頁與介面設計

介面採燕麥奶底色搭配深松石綠（`#24464C`）主色調，並於 `assets/style.css` 統一全站語意提示配色（冷調霧青綠 `st.info`、溫潤淺草綠 `st.success`、勃根地酒紅 `st.error`）：

| 分頁 | 主要功能 |
| :--- | :--- |
| **1. 風險總覽儀表板** | 依四級風險篩選收案病患、統計各風險人數、檢視體位警告與高關注個案處置建議 |
| **2. 單一病人歷程與趨勢圖** | 顯示個人風險橫幅、上限使用率進度條、有效累積劑量攀升趨勢圖與含作廢軌跡之給藥明細 |
| **3. 開藥前試算與正式給藥** | 非破壞性開藥前試算、強制確認最新體位勾選關卡、7 天補登與同日防重檢核、超標 409 阻擋與強制覆寫 |
| **4. 病人與體位資料管理** | 內含 5 個子分頁：**登錄身高體重 (BSA)**、**新增病人**（勾選個人化門檻即時解鎖）、**更新出生日期／個人化上限**、**刪除誤建病人**、**作廢給藥紀錄** |
| **5. 藥物規則與臨床標準** | 檢視 5 種心毒性藥物換算規則與臨床依據摘要；管理員可於此擴充院內藥物規則 |

側邊欄另提供**登入者名片、登出與變更密碼、四級門檻速查、台北榮總心毒性給藥規範彈窗**，以及**系統連線測試、Swagger 文件入口**與管理員專屬的**稽核日誌／員工密碼重設**工具。

---

## 系統架構與工程實踐亮點

- **純 Python 臨床領域核心（`src/anthracycline_monitor/domain/`）**
  - **自定義異常階層（`exceptions.py`）**：分流 `InvalidClinicalValueError`、`MissingBSAError`、`DoseLimitExceededError` 等臨床錯誤，於 FastAPI Router 精準對應 `HTTP 400 / 404 / 409`。
  - **抽象基底類別（`calculators.py`）**：以 `ABC` 與 `@abstractmethod` 定義 `BaseBSACalculator` 契約，實作 `MostellerCalculator` 與 `DuBoisCalculator` 兩種體表面積公式。
  - **不可變紀錄與 Dunder Methods（`dose_profile.py`）**：以 `namedtuple` 封裝 `DoseRecord`，並在 `CumulativeDoseProfile` 實作 `__add__`、`__len__`、`__str__`、`__repr__`、`__eq__`，開藥前試算可直接以 `projected = current_profile + planned_dose` 產出預測結果且不污染歷史資料。
  - **高效標準容器（`risk_policy.py`）**：結合 `ChainMap`（多層門檻）、`Counter`（儀表板四級人數統計）與 `defaultdict`（依病人分組給藥歷程）。
  - **稽核計時裝飾器（`decorators.py`）**：使用 `@wraps(func)` 與 Python 3.12 泛型語法實作 `@audit_clinical_calc`，解耦臨床算式與稽核邏輯。
- **後端 API 與資料層（FastAPI + SQLAlchemy + Pydantic）**
  - 建置正規化 SQLite 資料表（`patients`、`body_measurements`、`drug_rules`、`administrations`、`user_accounts`、`audit_logs`）。
  - 所有業務路由統一掛載於 `/api/v1`，搭配 Pydantic 欄位驗證與 `Depends` 進行資料庫 Session 與角色權限注入。
- **前後端解耦設計（Streamlit + `api_client.py`）**
  - 前端介面完全不直接存取資料庫，所有讀寫皆透過 `api_client.py` 攜帶憑證呼叫 FastAPI。
- **測試與程式碼品質（pytest + Ruff + uv）**
  - 以 `pytest`（`fixture`、`parametrize`、`raises`）搭配隔離暫存 SQLite 資料庫撰寫 **52 項單元與整合測試**，涵蓋領域演算法、臨床安全規則、RBAC 權限與稽核軌跡，並以 `Ruff` 維持零警告與統一排版。

---
## 專案目錄結構

```text
anthracycline_monitor/
├── pyproject.toml                       # uv 套件管理、FastAPI 入口、Ruff 與 Pytest 設定
├── uv.lock                              # 鎖定相依版本（確保環境 100% 可重現）
├── app.py                               # Streamlit 五大分頁前端介面
├── .streamlit/
│   └── config.toml                      # Streamlit 主題配色設定
├── assets/
│   └── style.css                        # 全站燕麥奶 × 松石綠主題與語意提示框樣式
├── frontend/                            # 院內 SSO 靜態登入入口頁面（HTML / CSS / JS）
├── scripts/
│   └── start_system.py                  # 一鍵同時啟動 FastAPI 後端與 Streamlit 前端
├── tests/
│   ├── conftest.py                      # 隔離暫存 SQLite 與雙角色測試憑證 Fixture
│   ├── test_domain.py                   # domain/ 純 Python 臨床核心單元測試
│   ├── test_auth_api.py                 # SSO 登入、工作階段與帳號認證 API 測試
│   ├── test_clinical_api.py             # /api/v1 臨床開藥、四級風險與高齡限縮整合測試
│   └── test_v2_clinical_security.py     # RBAC、軟作廢、7 天補登、密碼撤銷與稽核日誌測試
└── src/
    └── anthracycline_monitor/
        ├── __init__.py                  # 控管套件公開匯出介面 (__all__)
        ├── core/                        # 核心基礎設施（config / database / dependencies / security / exception_handlers）
        ├── domain/                      # 臨床領域核心（exceptions / calculators / dose_profile / risk_policy / decorators）
        ├── models/                      # SQLAlchemy ORM 資料表定義（patients / administrations / users / audit）
        ├── schemas/                     # Pydantic 輸入驗證與輸出模型（auth / clinical / patient / audit）
        ├── data_loader.py               # 初始化 5 種藥物規則、測試帳號與 6 位臨床 Demo 個案
        ├── services/                    # 應用服務層（臨床計算、帳號安全、稽核日誌寫入）
        ├── routers/                     # FastAPI /api/v1 路由群組（認證、臨床、病人、藥物、稽核）
        ├── api_client.py                # Streamlit 專用 HTTP Client
        └── main.py                      # FastAPI 應用程式主入口與登入靜態頁掛載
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

**一鍵啟動系統（建議）**
```bash
uv run python scripts/start_system.py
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