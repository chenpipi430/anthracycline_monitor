"""Streamlit clinical dashboard for the Anthracycline Dose Monitor."""

import html
import json
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from anthracycline_monitor import api_client
from anthracycline_monitor.api_client import DEFAULT_BASE_URL, ApiClientError
from anthracycline_monitor.domain import calculate_age

st.set_page_config(
    page_title="Anthracycline 藥物累積劑量監測系統",
    layout="wide",
)

api_client.register_token_provider(lambda: st.session_state.get("auth_token"))

STYLE_PATH = Path(__file__).parent / "assets" / "style.css"

RISK_LABELS: dict[str, str] = {
    "SAFE": "🟢 SAFE｜低風險",
    "MODERATE": "🔵 MODERATE｜中度警戒（≥ 250 mg/m²）",
    "HIGH": "🟠 HIGH｜高風險門檻（≥ 400 mg/m²）",
    "CRITICAL": "🔴 CRITICAL｜已達終生上限",
}

RISK_CELL_STYLES: dict[str, str] = {
    "SAFE": "background-color: #DCFCE7; color: #166534; font-weight: 700;",
    "MODERATE": "background-color: #DBEAFE; color: #1E40AF; font-weight: 700;",
    "HIGH": "background-color: #FFEDD5; color: #9A3412; font-weight: 700;",
    "CRITICAL": "background-color: #FEE2E2; color: #991B1B; font-weight: 700;",
}

STATUS_CELL_STYLES: dict[str, str] = {
    "ACTIVE": "color: #166534; font-weight: 600;",
    "VOIDED": (
        "background-color: #F3F4F6; color: #6B7280; text-decoration: line-through;"
    ),
}

AUDIT_ACTION_OPTIONS: list[str] = [
    "全部",
    "ADMIN_OVERRIDE_CREATED",
    "ADMIN_VOIDED",
    "PATIENT_LIMIT_UPDATED",
    "PATIENT_DELETED",
    "DRUG_CREATED",
    "PASSWORD_CHANGED",
    "PASSWORD_RESET_BY_ADMIN",
]


def load_custom_css(css_path: Path) -> None:
    """Inject external CSS stylesheet into the Streamlit app."""
    if css_path.exists():
        css_text = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css_text}</style>", unsafe_allow_html=True)


def set_flash_success(slot: str, message: str) -> None:
    """Persist a success message across st.rerun()."""
    st.session_state[f"flash_success_{slot}"] = message


def show_flash_success(slot: str) -> None:
    """Display and clear a pending success message after st.rerun()."""
    msg = st.session_state.pop(f"flash_success_{slot}", None)
    if msg:
        st.success(msg)


def render_risk_banner(risk_level: str, recommendation: str) -> None:
    """Display a styled clinical risk card with semantic left accent bar."""
    label = html.escape(RISK_LABELS.get(risk_level, risk_level))
    body = html.escape(recommendation)
    tier_class = f"risk-card-{risk_level.lower()}"
    card_html = (
        f'<div class="risk-card {tier_class}">'
        f'<div class="risk-card-header">風險等級：{label}</div>'
        f'<p class="risk-card-body">{body}</p>'
        "</div>"
    )
    st.markdown(card_html, unsafe_allow_html=True)


def style_risk_cell(value: str) -> str:
    """Apply semantic badge colors to the risk_level column in DataFrames."""
    return RISK_CELL_STYLES.get(str(value), "")


def style_status_cell(value: str) -> str:
    """Apply subtle status styling to ACTIVE / VOIDED administrations."""
    return STATUS_CELL_STYLES.get(str(value), "")


def format_patient_option(patient: dict) -> str:
    """Format a patient record for Streamlit selectboxes."""
    return (
        f"{patient['patient_id']} — {patient['name']} "
        f"({patient['sex']}, {patient['age']} 歲)"
    )


def redirect_top_window(target_url: str) -> None:
    """Replace top-level browser URL without leaving a Back history entry."""
    safe_url = json.dumps(target_url)
    components.html(
        f"""
        <script>
            const parentDoc = window.parent.document;
            parentDoc.documentElement.style.visibility = "hidden";
            const target = {safe_url};
            const s = parentDoc.createElement("script");
            s.textContent = (
                "window.location.replace(" + JSON.stringify(target) + ");"
            );
            parentDoc.head.appendChild(s);
        </script>
        """,
        height=0,
        width=0,
    )


def inject_bfcache_guard() -> None:
    """Hide and reload if Chrome restores this page from back-forward cache."""
    components.html(
        """
        <script>
            const parentDoc = window.parent.document;
            if (!window.parent.__cdssBfcacheGuard) {
                const s = parentDoc.createElement("script");
                s.textContent = `
                    window.__cdssBfcacheGuard = true;
                    window.addEventListener("pageshow", (event) => {
                        const entries = performance.getEntriesByType("navigation");
                        const nav = entries[0];
                        const isBack = nav && nav.type === "back_forward";
                        if (event.persisted || isBack) {
                            document.documentElement.style.visibility = "hidden";
                            window.location.reload();
                        }
                    });
                `;
                parentDoc.head.appendChild(s);
            }
        </script>
        """,
        height=0,
        width=0,
    )


def render_sso_gate(login_url: str, message: str | None = None) -> None:
    """Block unauthenticated visits and replace URL with the SSO login page."""
    redirect_top_window(login_url)
    st.info(message or "正在導向院內單一登入入口...")
    safe_url = html.escape(login_url, quote=True)
    st.markdown(
        f'<a href="{safe_url}" target="_self">若未自動跳轉，請點此前往登入頁</a>',
        unsafe_allow_html=True,
    )
    st.stop()


def ensure_authenticated(api_base_url: str) -> dict:
    """Validate the HttpOnly SSO session cookie against FastAPI."""
    login_url = f"{api_base_url}/web/login.html"
    cookie_token = st.context.cookies.get("cdss_session")
    token = str(cookie_token) if cookie_token else None

    if not token:
        st.session_state.pop("auth_token", None)
        st.session_state.pop("current_user", None)
        render_sso_gate(login_url)

    try:
        user = api_client.get_current_user(base_url=api_base_url, token=token)
        st.session_state["auth_token"] = token
        st.session_state["current_user"] = user
        return user
    except ApiClientError as exc:
        st.session_state.pop("auth_token", None)
        st.session_state.pop("current_user", None)
        render_sso_gate(
            login_url,
            message=f"登入憑證已失效（{exc.detail}），請重新登入。",
        )
    except RuntimeError as exc:
        st.error(str(exc))
        st.stop()

    return {}


@st.dialog("台北榮總 Anthracycline 心毒性給藥規範速查", width="large")
def show_clinical_guideline_dialog(api_base_url: str) -> None:
    """Display live drug conversion table and VGH cardiotoxicity guidelines."""
    st.markdown("#### 1. 院內心臟毒性藥物 Doxorubicin 等效換算表")
    st.caption("即時載入自後端資料庫（`GET /api/v1/drugs`）")
    try:
        drugs = api_client.list_drugs(base_url=api_base_url)
        drug_df = pd.DataFrame(
            [
                {
                    "代碼": d["drug_code"],
                    "藥品學名": d["drug_name"],
                    "DOX 等效係數": d["equiv_factor"],
                    "中度警戒 (mg/m²)": d["moderate_limit"],
                    "高風險門檻 (mg/m²)": d["high_limit"],
                    "標準終生上限 (mg/m²)": d["max_limit"],
                }
                for d in drugs
            ]
        )
        st.dataframe(drug_df, use_container_width=True, hide_index=True)
    except (ApiClientError, RuntimeError) as exc:
        st.error(f"無法載入藥物規範：{exc}")

    st.divider()
    st.markdown("#### 2. 四級心臟毒性風險與心超監測建議")
    st.markdown(
        "\n".join(
            [
                "- **高齡自動限縮**：系統依出生年月日動態計算實歲，"
                "滿 **70 歲（含）**自動將終生上限調降為 **450 mg/m²**"
                "（若另有醫囑個人化上限則優先套用）。",
                "- **🟢 SAFE（< 250 mg/m²）**：依常規療程監測心臟功能。",
                "- **🔵 MODERATE（250 – 399.9 mg/m²）**：即使無臨床症狀，"
                "亦建議安排心臟超音波評估 **LVEF** 與 **GLS**。",
                "- **🟠 HIGH（400 – 549.9 mg/m²）**：每增加 **50 mg/m²** "
                "（或每 1–2 療程）重評心臟超音波，"
                "並評估調整劑量或併用 **Dexrazoxane**。",
                "- **🔴 CRITICAL（≥ 550 mg/m²，高齡 ≥ 450 mg/m²）**："
                "系統以 **HTTP 409** 預設阻擋開藥，"
                "須經主治醫師審核、勾選覆寫並填寫臨床理由方可給藥。",
            ]
        )
    )


@st.dialog("變更個人密碼")
def show_change_password_dialog(api_base_url: str, username: str) -> None:
    """Allow the logged-in user to change their own password (username locked)."""
    st.caption(f"登入帳號：`{username}`（帳號為稽核識別主鍵，不可修改）")
    with st.form("change_password_form"):
        curr_pwd = st.text_input("目前密碼", type="password")
        new_pwd = st.text_input("新密碼（至少 6 碼）", type="password")
        confirm_pwd = st.text_input("確認新密碼", type="password")
        submitted = st.form_submit_button("確認變更密碼", use_container_width=True)

    if submitted:
        if not curr_pwd or not new_pwd:
            st.error("請完整輸入目前密碼與新密碼。")
        elif new_pwd != confirm_pwd:
            st.error("兩次輸入的新密碼不一致。")
        else:
            try:
                api_client.change_password(
                    current_password=curr_pwd,
                    new_password=new_pwd,
                    base_url=api_base_url,
                )
                st.session_state.pop("auth_token", None)
                st.session_state.pop("current_user", None)
                redirect_top_window(f"{api_base_url}/api/v1/auth/sso-logout")
                st.stop()
            except (ApiClientError, RuntimeError) as exc:
                st.error(f"變更失敗：{exc}")


@st.dialog("管理員：重設員工密碼")
def show_admin_reset_password_dialog(api_base_url: str) -> None:
    """Allow an administrator to reset another staff user's password."""
    try:
        users = api_client.list_users(base_url=api_base_url)
    except (ApiClientError, RuntimeError) as exc:
        st.error(f"無法載入帳號清單：{exc}")
        return

    user_options = {
        f"{u['username']} — {u['display_name']} ({u['department']} · {u['role']})": u[
            "username"
        ]
        for u in users
    }
    with st.form("admin_reset_password_form"):
        target_label = st.selectbox("選擇重設對象帳號", list(user_options.keys()))
        new_pwd = st.text_input("設定新密碼（至少 6 碼）", type="password")
        reason = st.text_input(
            "重設原因（必填，將寫入稽核日誌）",
            placeholder="例如：忘記密碼，經核對員工編號重設",
        )
        submitted = st.form_submit_button("執行重設並撤銷舊工作階段")

    if submitted:
        if len(new_pwd) < 6 or len(reason.strip()) < 2:
            st.error("請輸入至少 6 碼新密碼與完整重設原因。")
        else:
            try:
                res = api_client.admin_reset_password(
                    username=user_options[target_label],
                    new_password=new_pwd,
                    reason=reason,
                    base_url=api_base_url,
                )
                st.success(res["message"])
            except (ApiClientError, RuntimeError) as exc:
                st.error(f"重設失敗：{exc}")


@st.dialog("系統安全與臨床稽核日誌（Audit Log）", width="large")
def show_audit_log_dialog(api_base_url: str) -> None:
    """Inspect and export append-only clinical and account audit logs."""
    f1, f2 = st.columns(2)
    with f1:
        action_filter = st.selectbox(
            "依事件類型篩選",
            AUDIT_ACTION_OPTIONS,
            key="audit_action_filter",
        )
    with f2:
        actor_filter = st.text_input(
            "依操作帳號篩選（選填）",
            placeholder="例如：dr_chen 或 admin_sys",
            key="audit_actor_filter",
        )

    try:
        logs = api_client.list_audit_logs(
            action=None if action_filter == "全部" else action_filter,
            actor_username=actor_filter or None,
            base_url=api_base_url,
        )
    except (ApiClientError, RuntimeError) as exc:
        st.error(f"載入稽核日誌失敗：{exc}")
        return

    if not logs:
        st.info("目前篩選條件下尚無稽核紀錄。")
        return

    col_map = {
        "log_id": "編號",
        "created_at": "發生時間",
        "actor_username": "操作帳號",
        "actor_role": "角色",
        "action": "事件代碼",
        "target_type": "對象類型",
        "target_id": "對象編號",
        "detail": "異動摘要與理由",
    }
    df_logs = pd.DataFrame(logs)[list(col_map.keys())].rename(columns=col_map)
    st.dataframe(df_logs, use_container_width=True, hide_index=True)

    csv_bytes = df_logs.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "匯出稽核日誌 (CSV)",
        data=csv_bytes,
        file_name=f"audit_logs_{date.today().isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,
    )


load_custom_css(STYLE_PATH)

base_url = st.session_state.get("api_base_url", DEFAULT_BASE_URL).rstrip("/")
current_user = ensure_authenticated(base_url)
inject_bfcache_guard()

role_code = str(current_user.get("role_code", "physician"))
has_clinical_access = role_code in ("physician", "admin")
is_admin = role_code == "admin"

# ==========================================
# Header & Sidebar
# ==========================================
st.markdown(
    """
    <div class="clinical-hero">
        <span class="clinical-hero-badge">TAIPEI VGH · CARDIO-ONCOLOGY CDSS</span>
        <h1>Anthracycline 終生累積劑量與心臟毒性監測系統</h1>
        <p>
            整合台北榮總終生劑量標準（550 mg/m²）、70 歲以上高齡自動限縮
            （450 mg/m²）與 250 / 400 mg/m² 臨床心臟超音波監測決策輔助
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    display_name = html.escape(str(current_user.get("display_name", "醫護人員")))
    department = html.escape(str(current_user.get("department", "")))
    role = html.escape(str(current_user.get("role", "")))
    dept_role = f"{department} · {role}" if department and role else department or role
    avatar_char = display_name[:1] if display_name else "醫"

    st.markdown(
        f"""
        <div class="clinician-card">
            <div class="clinician-avatar">{avatar_char}</div>
            <div>
                <div class="clinician-name">{display_name}</div>
                <div class="clinician-role">{dept_role}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button(
        "登出系統",
        key="sidebar_logout_btn",
        use_container_width=True,
    ):
        try:
            api_client.logout(base_url=base_url)
        except (ApiClientError, RuntimeError):
            pass
        st.session_state.pop("auth_token", None)
        st.session_state.pop("current_user", None)
        redirect_top_window(f"{base_url}/api/v1/auth/sso-logout")
        st.stop()

    if st.button(
        "變更登入密碼",
        key="sidebar_change_pwd_btn",
        use_container_width=True,
    ):
        show_change_password_dialog(
            base_url,
            str(current_user.get("username", "")),
        )

    st.divider()
    st.markdown(
        '<div class="sidebar-section-title">四級風險門檻標準</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class="risk-legend-list">
            <div class="risk-legend-item">
                <span class="risk-dot dot-safe"></span>
                <div><strong>SAFE</strong>：低於 250 mg/m²</div>
            </div>
            <div class="risk-legend-item">
                <span class="risk-dot dot-moderate"></span>
                <div><strong>MODERATE</strong>：達 250 mg/m²<br>
                <small>建議心超評估 LVEF / GLS</small></div>
            </div>
            <div class="risk-legend-item">
                <span class="risk-dot dot-high"></span>
                <div><strong>HIGH</strong>：達 400 mg/m²<br>
                <small>每 +50 重評、評估 Dexrazoxane</small></div>
            </div>
            <div class="risk-legend-item">
                <span class="risk-dot dot-critical"></span>
                <div><strong>CRITICAL</strong>：達終生上限<br>
                <small>一般 550 / ≥70 歲 450，阻擋開藥</small></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button(
        "榮總心毒性給藥規範速查",
        key="sidebar_guideline_btn",
        type="primary",
        use_container_width=True,
    ):
        show_clinical_guideline_dialog(base_url)

    st.divider()
    st.markdown(
        '<div class="sidebar-section-title">資訊部工具人，只給資訊部使喚</div>',
        unsafe_allow_html=True,
    )

    if is_admin:
        if st.button(
            "檢視系統稽核日誌 (Audit Log)",
            key="sidebar_audit_log_btn",
            use_container_width=True,
        ):
            show_audit_log_dialog(base_url)

        if st.button(
            "重設員工帳號密碼",
            key="sidebar_admin_reset_btn",
            use_container_width=True,
        ):
            show_admin_reset_password_dialog(base_url)

    st.link_button(
        "FastAPI Swagger 互動文件",
        url=f"{base_url}/docs",
        use_container_width=True,
    )

    with st.expander("系統連線設定", expanded=False):
        new_base_url = st.text_input(
            "FastAPI Server URL",
            value=base_url,
            key="api_base_url",
        ).rstrip("/")
        if new_base_url:
            base_url = new_base_url

        if st.button("測試後端連線", use_container_width=True):
            try:
                health = api_client.check_health(base_url=base_url)
                st.success(f"連線正常：{health.get('message', 'OK')}")
            except (ApiClientError, RuntimeError) as exc:
                st.error(str(exc))

# 預載病人與藥物清單供各分頁共用
try:
    all_patients = api_client.list_patients(base_url=base_url)
    all_drugs = api_client.list_drugs(base_url=base_url)
except (ApiClientError, RuntimeError) as exc:
    st.error(f"初始化資料載入失敗：{exc}")
    st.info("請先啟動系統服務：`uv run python scripts/start_system.py`")
    st.stop()

# ==========================================
# Five Main Functional Tabs
# ==========================================
tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "1. 風險總覽儀表板",
        "2. 單一病人歷程與趨勢圖",
        "3. 開藥前試算與正式給藥",
        "4. 病人與體位資料管理",
        "5. 藥物規則與臨床標準",
    ]
)

# ------------------------------------------
# Tab 1: Cohort Risk Dashboard
# ------------------------------------------
with tab1:
    st.header("收案病人心臟毒性風險總覽")

    filter_col, _ = st.columns([1, 3])
    with filter_col:
        risk_filter = st.selectbox(
            "依風險等級篩選",
            ["全部", "CRITICAL", "HIGH", "MODERATE", "SAFE"],
        )

    try:
        dashboard = api_client.get_dashboard_summary(
            risk_level=None if risk_filter == "全部" else risk_filter,
            base_url=base_url,
        )
        counts = dashboard["risk_counts"]

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("總收案人數", dashboard["total_patients"])
        c2.metric("🔴 CRITICAL", counts.get("CRITICAL", 0))
        c3.metric("🟠 HIGH (≥400)", counts.get("HIGH", 0))
        c4.metric("🔵 MODERATE (≥250)", counts.get("MODERATE", 0))
        c5.metric("🟢 SAFE", counts.get("SAFE", 0))

        rows = dashboard["patients"]
        if not rows:
            st.info("目前篩選條件下無病人紀錄。")
        else:
            df_dash = pd.DataFrame(rows)
            display_cols = {
                "patient_id": "病人編號",
                "name": "姓名",
                "sex": "性別",
                "age": "實歲",
                "latest_bsa": "最新 BSA (m²)",
                "administration_count": "有效給藥次數",
                "cumulative_dose": "累積等效劑量 (mg/m²)",
                "max_limit": "適用上限 (mg/m²)",
                "risk_level": "風險等級",
                "bsa_warning": "體位狀態提醒",
                "risk_note": "臨床備註",
            }
            df_view = df_dash[list(display_cols.keys())].rename(columns=display_cols)
            styled_df = df_view.style.map(style_risk_cell, subset=["風險等級"])
            st.dataframe(styled_df, use_container_width=True, hide_index=True)

            st.subheader("高關注個案臨床處置建議")
            priority_rows = [
                r for r in rows if r["risk_level"] in ("CRITICAL", "HIGH", "MODERATE")
            ]
            if not priority_rows:
                st.success("目前清單內無中度以上風險病人。")
            else:
                for item in priority_rows:
                    with st.expander(
                        f"{item['patient_id']} {item['name']}（"
                        f"{item['cumulative_dose']} / {item['max_limit']} mg/m²，"
                        f"{item['risk_level']}）"
                    ):
                        render_risk_banner(
                            item["risk_level"],
                            item["monitoring_recommendation"],
                        )
                        if item["bsa_warning"]:
                            st.warning(f"體重提醒：{item['bsa_warning']}")
    except (ApiClientError, RuntimeError) as exc:
        st.error(f"載入儀表板失敗：{exc}")

# ------------------------------------------
# Tab 2: Single Patient History & Chart
# ------------------------------------------
with tab2:
    st.header("單一病人累積歷程與劑量趨勢")

    if not all_patients:
        st.warning("目前資料庫中沒有任何病人。")
    else:
        patient_map = {format_patient_option(p): p["patient_id"] for p in all_patients}
        selected_label = st.selectbox(
            "選擇查詢病人",
            list(patient_map.keys()),
            key="tab2_patient_select",
        )
        selected_pid = patient_map[selected_label]

        try:
            summary = api_client.get_patient_summary(selected_pid, base_url=base_url)
            patient = summary["patient"]
            assessment = summary["assessment"]
            latest_m = summary["latest_measurement"]

            render_risk_banner(
                assessment["risk_level"],
                assessment["monitoring_recommendation"],
            )

            if summary["bsa_warning"]:
                st.warning(f"體重時效警告：{summary['bsa_warning']}")

            note_parts = [f"出生年月日：{patient['birth_date']}（{patient['age']} 歲）"]
            if patient.get("risk_note"):
                note_parts.append(f"臨床備註：{patient['risk_note']}")
            st.caption(" ｜ ".join(note_parts))

            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("累積等效劑量", f"{assessment['cumulative_dose']:.2f} mg/m²")
            m2.metric("適用終生上限", f"{assessment['max_limit']:.0f} mg/m²")
            m3.metric("剩餘可用額度", f"{assessment['remaining_dose']:.2f} mg/m²")
            m4.metric("上限使用率", f"{assessment['utilization_pct']:.1f}%")
            m5.metric(
                "最新 BSA",
                f"{latest_m['bsa']:.4f} m²" if latest_m else "未登錄",
                delta=latest_m["formula_used"] if latest_m else None,
            )

            progress_ratio = min(float(assessment["utilization_pct"]) / 100.0, 1.0)
            st.progress(
                progress_ratio,
                text=(
                    f"門檻進度：中度警戒 {assessment['moderate_limit']:.0f} | "
                    f"高風險 {assessment['high_limit']:.0f} | "
                    f"終生上限 {assessment['max_limit']:.0f} mg/m²"
                ),
            )

            timeline = summary["timeline"]
            active_timeline = [r for r in timeline if r["status"] == "ACTIVE"]

            if not timeline:
                st.info("此病人尚無歷史給藥紀錄。")
            else:
                if active_timeline:
                    st.subheader("有效累積等效劑量攀升趨勢圖")
                    df_active = pd.DataFrame(active_timeline)
                    df_active["療程"] = [
                        f"#{idx} ({row['admin_date']})"
                        for idx, row in enumerate(active_timeline, start=1)
                    ]
                    chart_df = pd.DataFrame(
                        {
                            "累積等效劑量 (mg/m²)": (
                                df_active["cumulative_dose_mg_m2"].values
                            ),
                            "中度警戒線": assessment["moderate_limit"],
                            "高風險門檻": assessment["high_limit"],
                            "終生上限": assessment["max_limit"],
                        },
                        index=df_active["療程"],
                    )
                    st.line_chart(chart_df, height=340)
                else:
                    st.info("目前無有效給藥紀錄可供繪製趨勢圖（均已作廢）。")

                st.subheader("歷次給藥明細（含作廢軌跡）")
                df_tl = pd.DataFrame(timeline)
                tl_cols = {
                    "admin_id": "紀錄編號",
                    "admin_date": "給藥日期",
                    "status": "狀態",
                    "drug_code": "藥品代碼",
                    "drug_name": "藥品名稱",
                    "dose_mg": "實際劑量 (mg)",
                    "bsa_used": "使用 BSA (m²)",
                    "equiv_dose_mg_m2": "單次等效 (mg/m²)",
                    "cumulative_dose_mg_m2": "當下累積 (mg/m²)",
                    "ordered_by": "開立醫師",
                    "override_reason": "超標覆寫理由",
                    "void_reason": "作廢原因",
                }
                df_tl_view = df_tl[list(tl_cols.keys())].rename(columns=tl_cols)
                styled_tl = df_tl_view.style.map(style_status_cell, subset=["狀態"])
                st.dataframe(styled_tl, use_container_width=True, hide_index=True)
        except (ApiClientError, RuntimeError) as exc:
            st.error(f"讀取病人摘要失敗：{exc}")

# ------------------------------------------
# Tab 3: Pre-order Simulation & Administration
# ------------------------------------------
with tab3:
    st.header("開藥前劑量試算與正式給藥寫入")

    if not has_clinical_access:
        st.info("目前帳號無臨床操作權限。")
    elif not all_patients or not all_drugs:
        st.warning("請確認資料庫至少有一位病人與一筆藥物規則。")
    else:
        st.write(
            "系統強制檢查：超過 7 天禁止回溯補登、同日同藥品禁止重複開單；"
            "若預估劑量達終生上限（CRITICAL），預設阻擋寫入（HTTP 409），"
            "強制覆寫須填寫臨床理由並寫入稽核日誌。"
        )
        st.info(
            "開藥提醒：系統會依最新體位紀錄計算 BSA 並換算等效劑量。"
            "開立或補登給藥前，請先至「4. 病人與體位資料管理」自行核對"
            "病患最新身高體重紀錄，避免誤用過期或尚未補登的體位資料。"
        )

        sim_patient_map = {
            format_patient_option(p): p["patient_id"] for p in all_patients
        }
        sim_drug_map = {
            (f"{d['drug_code']} — {d['drug_name']} (等效係數 {d['equiv_factor']})"): d[
                "drug_code"
            ]
            for d in all_drugs
        }

        col_a, col_b = st.columns(2)
        with col_a:
            sim_patient_label = st.selectbox(
                "選擇病人",
                list(sim_patient_map.keys()),
                key="tab3_patient_select",
            )
            sim_pid = sim_patient_map[sim_patient_label]
            planned_dose_mg = st.number_input(
                "預計給藥劑量 (mg，必須大於 0)",
                min_value=0.1,
                value=130.0,
                step=5.0,
                key="tab3_dose_mg",
            )
        with col_b:
            sim_drug_label = st.selectbox(
                "選擇藥品",
                list(sim_drug_map.keys()),
                key="tab3_drug_select",
            )
            sim_drug_code = sim_drug_map[sim_drug_label]
            planned_date = st.date_input(
                "預計／實際給藥日期（補登限 7 天內）",
                value=date.today(),
                key="tab3_admin_date",
            )

        confirm_bsa = st.checkbox(
            "我已至「4. 病人與體位資料管理」自行確認病患最新身高體重（BSA）紀錄",
            value=False,
            key=f"tab3_confirm_bsa_{sim_pid}",
        )

        force_override = st.checkbox(
            "醫師已評估心超與保護劑策略，強制覆寫終生上限 (force_override)",
            value=False,
            key="tab3_force_override",
        )
        override_reason = ""
        if force_override:
            override_reason = st.text_input(
                "強制覆寫臨床理由（必填，將寫入稽核日誌）",
                placeholder="例如：LVEF 正常且併用 Dexrazoxane，無其他替代療程",
                key="tab3_override_reason",
            )

        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            run_sim = st.button(
                "1. 試算開藥風險（不寫入資料庫）",
                type="secondary",
                use_container_width=True,
            )
        with btn_col2:
            commit_admin = st.button(
                "2. 確認寫入正式給藥紀錄",
                type="primary",
                disabled=not confirm_bsa,
                use_container_width=True,
            )

        if run_sim:
            try:
                sim_res = api_client.simulate_dose(
                    patient_id=sim_pid,
                    drug_code=sim_drug_code,
                    dose_mg=float(planned_dose_mg),
                    planned_date=planned_date.isoformat(),
                    base_url=base_url,
                )
                st.session_state["last_simulation"] = sim_res
            except (ApiClientError, RuntimeError) as exc:
                st.session_state.pop("last_simulation", None)
                st.error(f"試算失敗：{exc}")

        if commit_admin:
            try:
                created = api_client.create_administration(
                    patient_id=sim_pid,
                    drug_code=sim_drug_code,
                    admin_date=planned_date.isoformat(),
                    dose_mg=float(planned_dose_mg),
                    force_override=force_override,
                    override_reason=override_reason or None,
                    base_url=base_url,
                )
                st.session_state.pop("last_simulation", None)
                msg = (
                    f"正式給藥紀錄已寫入！紀錄編號：{created['admin_id']}，"
                    f"本次換算等效劑量：{created['equiv_dose_mg_m2']} mg/m²。"
                )
                st.success(msg)
                st.info("可切換至「2. 單一病人歷程與趨勢圖」查看即時更新的累積曲線。")
            except ApiClientError as exc:
                if exc.status_code == 409:
                    st.error(f"安全阻擋（HTTP 409）：{exc.detail}")
                else:
                    st.error(f"給藥寫入失敗：{exc}")
            except RuntimeError as exc:
                st.error(str(exc))

        if "last_simulation" in st.session_state:
            sim_data = st.session_state["last_simulation"]
            curr = sim_data["current_assessment"]
            proj = sim_data["projected_assessment"]

            st.divider()
            st.subheader(
                f"試算結果預覽：{sim_data['patient_id']} — "
                f"{sim_data['drug_name']} {sim_data['planned_dose_mg']} mg"
            )
            if sim_data["bsa_warning"]:
                st.warning(f"體位警告：{sim_data['bsa_warning']}")

            s1, s2, s3, s4 = st.columns(4)
            s1.metric("使用 BSA", f"{sim_data['bsa_used']:.4f} m²")
            s2.metric(
                "本次換算等效劑量",
                f"+{sim_data['planned_equiv_dose_mg_m2']:.2f} mg/m²",
            )
            s3.metric(
                "目前累積劑量",
                f"{curr['cumulative_dose']:.2f} mg/m²",
                delta=curr["risk_level"],
                delta_color="off",
            )
            s4.metric(
                "給藥後預計累積",
                f"{proj['cumulative_dose']:.2f} mg/m²",
                delta=(
                    f"上限 {proj['max_limit']:.0f} mg/m² ({proj['utilization_pct']}%)"
                ),
                delta_color="inverse" if sim_data["exceeds_max_limit"] else "normal",
            )

            render_risk_banner(
                proj["risk_level"],
                proj["monitoring_recommendation"],
            )
            st.caption(f"預測檔案摘要（Dunder __str__）：{sim_data['profile_summary']}")

# ------------------------------------------
# Tab 4: Patient & Body Measurement Management
# ------------------------------------------
with tab4:
    st.header("病人資料與體位量測（BSA）管理")

    if not has_clinical_access:
        st.info("目前帳號無臨床操作權限。")
    else:
        sub_bsa, sub_add, sub_edit, sub_del, sub_void = st.tabs(
            [
                "登錄身高體重 (BSA)",
                "新增病人",
                "更新出生日期／個人化上限",
                "刪除誤建病人",
                "作廢給藥紀錄",
            ]
        )

        with sub_bsa:
            if not all_patients:
                st.info("尚無病人可登錄體位。")
            else:
                bsa_pmap = {
                    format_patient_option(p): p["patient_id"] for p in all_patients
                }
                bsa_plabel = st.selectbox(
                    "選擇病人",
                    list(bsa_pmap.keys()),
                    key="tab4_bsa_patient",
                )
                bsa_pid = bsa_pmap[bsa_plabel]

                with st.form("add_measurement_form"):
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        m_date = st.date_input("量測日期", value=date.today())
                    with c2:
                        height_cm = st.number_input(
                            "身高 (cm)",
                            min_value=1.0,
                            max_value=250.0,
                            value=168.0,
                            step=0.5,
                        )
                    with c3:
                        weight_kg = st.number_input(
                            "體重 (kg)",
                            min_value=1.0,
                            max_value=300.0,
                            value=65.0,
                            step=0.5,
                        )
                    with c4:
                        formula = st.selectbox(
                            "BSA 計算公式 (ABC)", ["Mosteller", "DuBois"]
                        )

                    submit_bsa = st.form_submit_button("計算並儲存 BSA")

                if submit_bsa:
                    try:
                        saved_m = api_client.create_measurement(
                            patient_id=bsa_pid,
                            measured_date=m_date.isoformat(),
                            height_cm=float(height_cm),
                            weight_kg=float(weight_kg),
                            formula=formula,
                            base_url=base_url,
                        )
                        msg = (
                            f"體位紀錄 {saved_m['measurement_id']} 已儲存！"
                            f"以 {saved_m['formula_used']} 算得 BSA = "
                            f"{saved_m['bsa']:.4f} m²。"
                        )
                        st.success(msg)
                    except (ApiClientError, RuntimeError) as exc:
                        st.error(f"儲存失敗：{exc}")

                try:
                    m_history = api_client.list_measurements(
                        bsa_pid,
                        base_url=base_url,
                    )
                    if m_history:
                        st.subheader(f"{bsa_pid} 歷史體位量測紀錄")
                        st.dataframe(
                            pd.DataFrame(m_history),
                            use_container_width=True,
                            hide_index=True,
                        )
                    else:
                        st.info("此病人尚無體位量測紀錄。")
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"查詢體位紀錄失敗：{exc}")

        with sub_add:
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                new_pid = st.text_input(
                    "病人編號",
                    placeholder="例如：P007",
                    key="add_p_id",
                )
            with c2:
                new_name = st.text_input(
                    "姓名",
                    placeholder="例如：林小明",
                    key="add_p_name",
                )
            with c3:
                new_birth = st.date_input(
                    "出生年月日（系統自動計算實歲）",
                    value=date(1971, 5, 20),
                    min_value=date(1910, 1, 1),
                    max_value=date.today(),
                    key="add_p_birth",
                )
            with c4:
                new_sex = st.selectbox("性別", ["M", "F"], key="add_p_sex")

            use_custom = st.checkbox(
                "設定個人化劑量門檻（例如胸部放療病史）",
                key="add_p_use_custom",
            )

            with st.form("create_patient_form"):
                l1, l2, l3 = st.columns(3)
                with l1:
                    c_mod = st.number_input(
                        "個人化中度警戒 (mg/m²)",
                        min_value=1.0,
                        value=150.0,
                        disabled=not use_custom,
                    )
                with l2:
                    c_high = st.number_input(
                        "個人化高風險門檻 (mg/m²)",
                        min_value=1.0,
                        value=200.0,
                        disabled=not use_custom,
                    )
                with l3:
                    c_max = st.number_input(
                        "個人化終生上限 (mg/m²)",
                        min_value=1.0,
                        value=250.0,
                        disabled=not use_custom,
                    )
                new_note = st.text_input("臨床備註（選填）")
                submit_patient = st.form_submit_button("新增病人")

            if submit_patient:
                if not new_pid.strip() or not new_name.strip():
                    st.error("請輸入病人編號與姓名。")
                else:
                    try:
                        created_p = api_client.create_patient(
                            patient_id=new_pid,
                            name=new_name,
                            birth_date=new_birth.isoformat(),
                            sex=new_sex,
                            custom_moderate_limit=(
                                float(c_mod) if use_custom else None
                            ),
                            custom_high_limit=float(c_high) if use_custom else None,
                            custom_max_limit=float(c_max) if use_custom else None,
                            risk_note=new_note or None,
                            base_url=base_url,
                        )
                        set_flash_success(
                            "add_patient",
                            f"已新增病人 {created_p['patient_id']}"
                            f"（{created_p['name']}，實歲 "
                            f"{created_p['age']} 歲）！",
                        )
                        st.rerun()
                    except (ApiClientError, RuntimeError) as exc:
                        st.error(f"新增失敗：{exc}")

            show_flash_success("add_patient")

        with sub_edit:
            if not all_patients:
                st.info("尚無病人可修改。")
            else:
                edit_pmap = {format_patient_option(p): p for p in all_patients}
                edit_label = st.selectbox(
                    "選擇要修改的病人",
                    list(edit_pmap.keys()),
                    key="tab4_edit_patient",
                )
                target_p = edit_pmap[edit_label]
                current_bd = date.fromisoformat(target_p["birth_date"])

                with st.form("update_patient_form"):
                    upd_birth = st.date_input(
                        "出生年月日（滿 70 歲將自動觸發 450 mg/m² 上限）",
                        value=current_bd,
                        min_value=date(1910, 1, 1),
                        max_value=date.today(),
                    )
                    st.caption(f"目前自動計算實歲：{calculate_age(current_bd)} 歲")
                    has_custom = target_p["custom_max_limit"] is not None
                    upd_use_custom = st.checkbox(
                        "啟用／保留個人化門檻覆寫（異動將寫入稽核日誌）",
                        value=has_custom,
                    )
                    u1, u2, u3 = st.columns(3)
                    with u1:
                        upd_mod = st.number_input(
                            "中度警戒",
                            min_value=1.0,
                            value=float(target_p["custom_moderate_limit"] or 150.0),
                        )
                    with u2:
                        upd_high = st.number_input(
                            "高風險門檻",
                            min_value=1.0,
                            value=float(target_p["custom_high_limit"] or 200.0),
                        )
                    with u3:
                        upd_max = st.number_input(
                            "終生上限",
                            min_value=1.0,
                            value=float(target_p["custom_max_limit"] or 250.0),
                        )
                    upd_note = st.text_input(
                        "臨床備註",
                        value=target_p.get("risk_note") or "",
                    )
                    submit_upd = st.form_submit_button("儲存修改")

                if submit_upd:
                    try:
                        updated_p = api_client.update_patient(
                            patient_id=target_p["patient_id"],
                            birth_date=upd_birth.isoformat(),
                            custom_moderate_limit=(
                                float(upd_mod) if upd_use_custom else None
                            ),
                            custom_high_limit=(
                                float(upd_high) if upd_use_custom else None
                            ),
                            custom_max_limit=(
                                float(upd_max) if upd_use_custom else None
                            ),
                            risk_note=upd_note or None,
                            include_limits=True,
                            base_url=base_url,
                        )
                        set_flash_success(
                            "edit_patient",
                            f"病人 {updated_p['patient_id']} 資料已更新"
                            f"（實歲：{updated_p['age']} 歲）。",
                        )
                        st.rerun()
                    except (ApiClientError, RuntimeError) as exc:
                        st.error(f"更新失敗：{exc}")

            show_flash_success("edit_patient")

        with sub_del:
            if not all_patients:
                st.info("尚無病人可刪除。")
            else:
                st.caption(
                    "依醫療病歷保存原則，已有歷史給藥紀錄之病人禁止刪除（HTTP 409）；"
                    "僅允許刪除尚無給藥史之誤建檔案。"
                )
                del_pmap = {
                    format_patient_option(p): p["patient_id"] for p in all_patients
                }
                del_label = st.selectbox(
                    "選擇要刪除的病人",
                    list(del_pmap.keys()),
                    key="tab4_del_patient",
                )
                del_pid = del_pmap[del_label]
                confirm_del = st.checkbox(
                    f"我確認要刪除 {del_pid} 及其體位紀錄（操作將寫入稽核日誌）"
                )
                if st.button(
                    "執行刪除",
                    type="primary",
                    disabled=not confirm_del,
                ):
                    try:
                        api_client.delete_patient(del_pid, base_url=base_url)
                        set_flash_success(
                            "del_patient",
                            f"已刪除尚無給藥史之病人 {del_pid}。",
                        )
                        st.rerun()
                    except (ApiClientError, RuntimeError) as exc:
                        st.error(f"刪除失敗：{exc}")

            show_flash_success("del_patient")

        with sub_void:
            if not all_patients:
                st.info("尚無病人可執行給藥作廢。")
            else:
                st.caption(
                    "作廢採軟刪除機制（標記為 VOIDED），"
                    "作廢後該筆劑量不再計入終生累積，"
                    "並同步寫入稽核日誌留存軌跡。"
                )
                void_pmap = {
                    format_patient_option(p): p["patient_id"] for p in all_patients
                }
                void_plabel = st.selectbox(
                    "選擇病人",
                    list(void_pmap.keys()),
                    key="tab4_void_patient",
                )
                void_pid = void_pmap[void_plabel]

                try:
                    void_summary = api_client.get_patient_summary(
                        void_pid,
                        base_url=base_url,
                    )
                    active_records = [
                        r for r in void_summary["timeline"] if r["status"] == "ACTIVE"
                    ]
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"讀取給藥紀錄失敗：{exc}")
                    active_records = []

                if not active_records:
                    st.info("此病人目前沒有可作廢的有效給藥紀錄。")
                else:
                    void_options = {
                        (
                            f"{r['admin_id']}｜{r['admin_date']} "
                            f"{r['drug_code']} {r['dose_mg']} mg "
                            f"({r['equiv_dose_mg_m2']} mg/m²)"
                        ): r["admin_id"]
                        for r in active_records
                    }
                    with st.form("void_admin_form"):
                        target_admin_label = st.selectbox(
                            "選擇欲作廢之有效紀錄",
                            list(void_options.keys()),
                        )
                        void_reason = st.text_input(
                            "作廢原因（必填，將寫入稽核日誌）",
                            placeholder="例如：病患當日發燒取消化療／劑量誤植",
                        )
                        submit_void = st.form_submit_button("確認作廢此紀錄")

                    if submit_void:
                        if len(void_reason.strip()) < 2:
                            st.error("請輸入至少 2 個字元的作廢原因。")
                        else:
                            try:
                                api_client.void_administration(
                                    patient_id=void_pid,
                                    admin_id=void_options[target_admin_label],
                                    reason=void_reason,
                                    base_url=base_url,
                                )
                                set_flash_success(
                                    "void_admin",
                                    "該筆給藥紀錄已標記作廢，並已重新計算累積劑量。",
                                )
                                st.rerun()
                            except (ApiClientError, RuntimeError) as exc:
                                st.error(f"作廢失敗：{exc}")

            show_flash_success("void_admin")

# ------------------------------------------
# Tab 5: Drug Conversion Rules & Clinical Reference
# ------------------------------------------
with tab5:
    st.header("藥物等效換算規則與臨床參考標準")
    st.write(
        "將心毒性藥物等效係數與門檻儲存在資料表而非寫死於程式碼中，"
        "確保臨床指引更新時可隨時擴充維護。"
    )

    if all_drugs:
        drug_cols = {
            "drug_code": "藥品代碼",
            "drug_name": "藥品學名",
            "equiv_factor": "Doxorubicin 等效係數",
            "moderate_limit": "中度警戒 (mg/m²)",
            "high_limit": "高風險門檻 (mg/m²)",
            "max_limit": "終生上限 (mg/m²)",
        }
        st.dataframe(
            pd.DataFrame(all_drugs)[list(drug_cols.keys())].rename(columns=drug_cols),
            use_container_width=True,
            hide_index=True,
        )

    if is_admin:
        with st.expander("新增心毒性監測藥物規則（管理員專用）"):
            with st.form("add_drug_form"):
                d1, d2, d3 = st.columns(3)
                with d1:
                    d_code = st.text_input("藥品代碼", placeholder="例如：LIPO")
                with d2:
                    d_name = st.text_input(
                        "藥品名稱",
                        placeholder="例如：Liposomal Dox",
                    )
                with d3:
                    d_factor = st.number_input(
                        "等效係數 (必須大於 0)",
                        min_value=0.01,
                        value=1.0,
                        step=0.05,
                    )
                d4, d5, d6 = st.columns(3)
                with d4:
                    d_mod = st.number_input("中度警戒", min_value=1.0, value=250.0)
                with d5:
                    d_high = st.number_input("高風險門檻", min_value=1.0, value=400.0)
                with d6:
                    d_max = st.number_input("終生上限", min_value=1.0, value=550.0)
                submit_drug = st.form_submit_button("新增藥物規則")

            if submit_drug:
                if not d_code.strip() or not d_name.strip():
                    st.error("請輸入藥品代碼與名稱。")
                else:
                    try:
                        created_d = api_client.create_drug(
                            drug_code=d_code,
                            drug_name=d_name,
                            equiv_factor=float(d_factor),
                            moderate_limit=float(d_mod),
                            high_limit=float(d_high),
                            max_limit=float(d_max),
                            base_url=base_url,
                        )
                        set_flash_success(
                            "add_drug",
                            f"已新增藥物規則：{created_d['drug_code']}。",
                        )
                        st.rerun()
                    except (ApiClientError, RuntimeError) as exc:
                        st.error(f"新增藥物規則失敗：{exc}")
        show_flash_success("add_drug")
    else:
        st.info("院內藥物換算規則之新增與維護，僅限系統管理員（admin_sys）帳號操作。")

    st.divider()
    st.subheader("系統臨床依據摘要")
    st.markdown(
        "\n".join(
            [
                (
                    "1. **終生累積上限標準**：參考台北榮總需累計終生劑量清單"
                    "（涵蓋 5 種心臟毒性藥物：Doxorubicin、Daunorubicin、"
                    "Epirubicin、Idarubicin、Mitoxantrone；標準上限 550 mg/m²）。"
                ),
                (
                    "2. **高齡族群自動限縮**：系統儲存病人出生年月日並即時計算實歲，"
                    "滿 70 歲（含）以上自動調降終生累積上限為 450 mg/m²。"
                ),
                (
                    "3. **分級心臟監測路徑**：達 250 mg/m² 建議無症狀亦安排心超"
                    "（LVEF / GLS）；達 400 mg/m² 後每增加 50 mg/m²（或每 1–2 療程）"
                    "重評心超並評估調整劑量或併用 Dexrazoxane。"
                ),
                (
                    "4. **等效換算係數**：採用 BC Cancer / eviQ 臨床指引標準"
                    "（DOX 1.0、EPI 0.67、DAU 0.5、IDA 5.0、MIT 10.0）。"
                ),
            ]
        )
    )
