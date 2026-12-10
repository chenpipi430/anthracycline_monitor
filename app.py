"""Streamlit clinical dashboard for the Anthracycline Dose Monitor."""

import html
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from anthracycline_monitor import api_client
from anthracycline_monitor.api_client import DEFAULT_BASE_URL, ApiClientError

st.set_page_config(
    page_title="Anthracycline 藥物累積劑量監測系統",
    layout="wide",
)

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


def load_custom_css(css_path: Path) -> None:
    """Inject external CSS stylesheet into the Streamlit app."""
    if css_path.exists():
        css_text = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css_text}</style>", unsafe_allow_html=True)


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


def format_patient_option(patient: dict) -> str:
    """Format a patient record for Streamlit selectboxes."""
    return (
        f"{patient['patient_id']} — {patient['name']} "
        f"({patient['sex']}, {patient['age']} 歲)"
    )


load_custom_css(STYLE_PATH)

# ==========================================
# Header & Sidebar
# ==========================================
st.markdown(
    """
    <div class="clinical-hero">
        <span class="clinical-hero-badge">CARDIO-ONCOLOGY CDSS</span>
        <h1>Anthracycline 終生累積劑量與心臟毒性監測系統</h1>
        <p>
            整合台北榮總終生劑量標準（550 mg/m²）、70 歲以上自動限縮（450 mg/m²）
            與 250 / 400 mg/m² 臨床心臟超音波監測決策輔助
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("系統連線設定")
    base_url = st.text_input(
        "FastAPI Server URL",
        value=DEFAULT_BASE_URL,
    ).rstrip("/")

    if st.button("測試後端連線", use_container_width=True):
        try:
            health = api_client.check_health(base_url=base_url)
            st.success(f"連線正常：{health.get('message', 'OK')}")
        except (ApiClientError, RuntimeError) as exc:
            st.error(str(exc))

    st.divider()
    st.subheader("四級風險門檻標準")
    st.markdown(
        "\n".join(
            [
                "- **🟢 SAFE**：低於 250 mg/m²",
                "- **🔵 MODERATE**：達 250 mg/m²（建議心超 LVEF / GLS）",
                "- **🟠 HIGH**：達 400 mg/m²（每 +50 重評、評估 Dexrazoxane）",
                "- **🔴 CRITICAL**：達上限（一般 550 / ≥70 歲 450，阻擋開藥）",
            ]
        )
    )

    st.divider()
    st.caption("Demo 測試個案導覽：")
    st.caption("• P001：剛跨 250（MODERATE）")
    st.caption("• P002：484 mg/m²（HIGH，開藥試算超標）")
    st.caption("• P003：DOX+EPI 混用超標（CRITICAL）")
    st.caption("• P004：胸放個人化 250 上限 + 體位過期")
    st.caption("• P005：新收案尚無 BSA（測試防呆）")
    st.caption("• P006：74 歲自動限縮 450 上限")

# 預載病人與藥物清單供各分頁共用
try:
    all_patients = api_client.list_patients(base_url=base_url)
    all_drugs = api_client.list_drugs(base_url=base_url)
except (ApiClientError, RuntimeError) as exc:
    st.error(f"初始化資料載入失敗：{exc}")
    st.info("請先在另一個終端機啟動後端：`uv run fastapi run`")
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
                "age": "年齡",
                "sex": "性別",
                "latest_bsa": "最新 BSA (m²)",
                "administration_count": "給藥次數",
                "cumulative_dose": "累積等效劑量 (mg/m²)",
                "max_limit": "適用上限 (mg/m²)",
                "utilization_pct": "上限佔比 (%)",
                "risk_level": "風險等級",
                "bsa_warning": "體位狀態提醒",
                "risk_note": "臨床備註",
            }
            df_view = df_dash[list(display_cols.keys())].rename(columns=display_cols)
            styled_df = df_view.style.map(style_risk_cell, subset=["風險等級"])
            st.dataframe(styled_df, use_container_width=True, hide_index=True)

            st.subheader("高關注個案臨床處置建議")
            priority_rows = [
                r
                for r in rows
                if r["risk_level"] in ("CRITICAL", "HIGH", "MODERATE")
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
                            st.warning(f"體位提醒：{item['bsa_warning']}")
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
                st.warning(f"體位時效警告：{summary['bsa_warning']}")

            if patient.get("risk_note"):
                st.caption(f"臨床備註：{patient['risk_note']}")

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
            if not timeline:
                st.info("此病人尚無歷史給藥紀錄。")
            else:
                st.subheader("累積等效劑量攀升趨勢圖")
                df_tl = pd.DataFrame(timeline)
                df_tl["療程"] = [
                    f"#{idx} ({row['admin_date']})"
                    for idx, row in enumerate(timeline, start=1)
                ]
                chart_df = pd.DataFrame(
                    {
                        "累積等效劑量 (mg/m²)": df_tl["cumulative_dose_mg_m2"].values,
                        "中度警戒線": assessment["moderate_limit"],
                        "高風險門檻": assessment["high_limit"],
                        "終生上限": assessment["max_limit"],
                    },
                    index=df_tl["療程"],
                )
                st.line_chart(chart_df, height=340)

                st.subheader("歷次給藥明細")
                tl_cols = {
                    "admin_id": "紀錄編號",
                    "admin_date": "給藥日期",
                    "drug_code": "藥品代碼",
                    "drug_name": "藥品名稱",
                    "dose_mg": "實際劑量 (mg)",
                    "bsa_used": "使用 BSA (m²)",
                    "equiv_dose_mg_m2": "單次等效 (mg/m²)",
                    "cumulative_dose_mg_m2": "當下累積 (mg/m²)",
                }
                st.dataframe(
                    df_tl[list(tl_cols.keys())].rename(columns=tl_cols),
                    use_container_width=True,
                    hide_index=True,
                )
        except (ApiClientError, RuntimeError) as exc:
            st.error(f"讀取病人摘要失敗：{exc}")

# ------------------------------------------
# Tab 3: Pre-order Simulation & Administration
# ------------------------------------------
with tab3:
    st.header("開藥前劑量試算與正式給藥寫入")
    st.write(
        "建議先點選「試算開藥風險」預覽給藥後的累積劑量與心超建議；"
        "若預估劑量達終生上限（CRITICAL），系統將預設阻擋寫入（HTTP 409）。"
    )

    if not all_patients or not all_drugs:
        st.warning("請確認資料庫至少有一位病人與一筆藥物規則。")
    else:
        sim_patient_map = {
            format_patient_option(p): p["patient_id"] for p in all_patients
        }
        sim_drug_map = {
            f"{d['drug_code']} — {d['drug_name']} (等效係數 {d['equiv_factor']})": d[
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
                "預計／實際給藥日期",
                value=date.today(),
                key="tab3_admin_date",
            )

        force_override = st.checkbox(
            "醫師已評估心超與保護劑策略，強制覆寫終生上限 (force_override)",
            value=False,
            key="tab3_force_override",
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
                    base_url=base_url,
                )
                st.session_state.pop("last_simulation", None)
                st.success(
                    f"正式給藥紀錄已寫入！紀錄編號：{created['admin_id']}，"
                    f"本次換算等效劑量：{created['equiv_dose_mg_m2']} mg/m²。"
                )
                st.info("可切換至「2. 單一病人歷程與趨勢圖」查看即時更新的累積曲線。")
            except ApiClientError as exc:
                if exc.status_code == 409:
                    st.error(
                        f"安全阻擋（HTTP 409）：{exc.detail}\n\n"
                        "若經臨床評估仍須給藥，"
                        "請勾選上方 force_override 後再送出。"
                    )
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
                    f"上限 {proj['max_limit']:.0f} mg/m² "
                    f"({proj['utilization_pct']}%)"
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

    sub_bsa, sub_add, sub_edit, sub_del = st.tabs(
        [
            "登錄身高體重 (BSA)",
            "新增病人",
            "更新年齡／個人化上限",
            "刪除病人（連帶清除）",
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
                    formula = st.selectbox("BSA 計算公式 (ABC)", ["Mosteller", "DuBois"])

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
                    st.success(
                        f"體位紀錄 {saved_m['measurement_id']} 已儲存！"
                        f"以 {saved_m['formula_used']} 公式算得 BSA = "
                        f"{saved_m['bsa']:.4f} m²。"
                    )
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"儲存失敗：{exc}")

            try:
                m_history = api_client.list_measurements(bsa_pid, base_url=base_url)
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
        with st.form("create_patient_form"):
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                new_pid = st.text_input("病人編號", placeholder="例如：P007")
            with c2:
                new_name = st.text_input("姓名", placeholder="例如：林小明")
            with c3:
                new_age = st.number_input("年齡", min_value=1, max_value=120, value=55)
            with c4:
                new_sex = st.selectbox("性別", ["M", "F"])

            use_custom = st.checkbox("設定個人化劑量門檻（例如胸部放療病史）")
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
                        age=int(new_age),
                        sex=new_sex,
                        custom_moderate_limit=float(c_mod) if use_custom else None,
                        custom_high_limit=float(c_high) if use_custom else None,
                        custom_max_limit=float(c_max) if use_custom else None,
                        risk_note=new_note or None,
                        base_url=base_url,
                    )
                    st.success(
                        f"已新增病人 {created_p['patient_id']}（{created_p['name']}）！"
                    )
                    st.rerun()
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"新增失敗：{exc}")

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

            with st.form("update_patient_form"):
                upd_age = st.number_input(
                    "年齡（≥70 歲將自動觸發 450 mg/m² 上限）",
                    min_value=1,
                    max_value=120,
                    value=int(target_p["age"]),
                )
                has_custom = target_p["custom_max_limit"] is not None
                upd_use_custom = st.checkbox(
                    "啟用／保留個人化門檻覆寫",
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
                        age=int(upd_age),
                        custom_moderate_limit=(
                            float(upd_mod) if upd_use_custom else None
                        ),
                        custom_high_limit=(float(upd_high) if upd_use_custom else None),
                        custom_max_limit=float(upd_max) if upd_use_custom else None,
                        risk_note=upd_note or None,
                        include_limits=True,
                        base_url=base_url,
                    )
                    st.success(
                        f"病人 {updated_p['patient_id']} 資料已更新（年齡："
                        f"{updated_p['age']} 歲）。"
                    )
                    st.rerun()
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"更新失敗：{exc}")

    with sub_del:
        if not all_patients:
            st.info("尚無病人可刪除。")
        else:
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
                f"我確認要刪除 {del_pid} 及其所有體位與給藥紀錄（無法復原）"
            )
            if st.button("執行連帶刪除", type="primary", disabled=not confirm_del):
                try:
                    api_client.delete_patient(del_pid, base_url=base_url)
                    st.success(f"已刪除病人 {del_pid} 與其所有關聯紀錄。")
                    st.rerun()
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"刪除失敗：{exc}")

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

    with st.expander("新增心毒性監測藥物規則"):
        with st.form("add_drug_form"):
            d1, d2, d3 = st.columns(3)
            with d1:
                d_code = st.text_input("藥品代碼", placeholder="例如：LIPO")
            with d2:
                d_name = st.text_input("藥品名稱", placeholder="例如：Liposomal Dox")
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
                    st.success(f"已新增藥物規則：{created_d['drug_code']}。")
                    st.rerun()
                except (ApiClientError, RuntimeError) as exc:
                    st.error(f"新增藥物規則失敗：{exc}")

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
                    "2. **高齡族群限縮規則**：依 Doxorubicin 用藥指導單張，"
                    "70 歲（含）以上病患終生累積上限自動調降為 450 mg/m²。"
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