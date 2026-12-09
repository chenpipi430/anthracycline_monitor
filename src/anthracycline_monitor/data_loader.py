"""Seed script to populate realistic clinical test cases into SQLite."""

from datetime import date, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from anthracycline_monitor.database import Base, SessionLocal, engine
from anthracycline_monitor.domain import (
    MostellerCalculator,
    calculate_equivalent_dose,
)
from anthracycline_monitor.models import (
    Administration,
    BodyMeasurement,
    DrugRule,
    Patient,
)


def seed_database(db: Session, reset: bool = True) -> None:
    """Populate 5 VGH cardiotoxic drug rules and 6 representative patients."""
    if reset:
        db.execute(delete(Administration))
        db.execute(delete(BodyMeasurement))
        db.execute(delete(Patient))
        db.execute(delete(DrugRule))
        db.commit()

    today = date.today()
    calc = MostellerCalculator()

    # 1. 榮總 5 種心臟毒性累積藥物（標準上限 550 / 預警 440；係數依 BC Cancer & eviQ）
    drugs = [
        DrugRule(
            drug_code="DOX",
            drug_name="Doxorubicin",
            equiv_factor=1.0,
            warning_limit=440.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="EPI",
            drug_name="Epirubicin",
            equiv_factor=0.67,
            warning_limit=440.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="DAU",
            drug_name="Daunorubicin",
            equiv_factor=0.5,
            warning_limit=440.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="IDA",
            drug_name="Idarubicin",
            equiv_factor=5.0,
            warning_limit=440.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="MIT",
            drug_name="Mitoxantrone",
            equiv_factor=10.0,
            warning_limit=440.0,
            max_limit=550.0,
        ),
    ]
    db.add_all(drugs)
    db.flush()

    # 直接由 drug_rules 產生係數對照表，確保單一事實來源
    drug_factors = {drug.drug_code: drug.equiv_factor for drug in drugs}

    # 2. 六位代表性臨床個案
    patients = [
        Patient(patient_id="P001", name="林雅婷", age=52, sex="F"),
        Patient(patient_id="P002", name="陳建宏", age=64, sex="M"),
        Patient(patient_id="P003", name="張淑芬", age=58, sex="F"),
        Patient(
            patient_id="P004",
            name="王志明",
            age=45,
            sex="M",
            custom_warning_limit=200.0,
            custom_max_limit=250.0,
            risk_note="曾接受胸部放射治療，個人化上限調降至 250 mg/m^2",
        ),
        Patient(
            patient_id="P005",
            name="劉明哲",
            age=62,
            sex="M",
            risk_note="新收案，尚未登錄身高體重",
        ),
        Patient(
            patient_id="P006",
            name="吳秀蘭",
            age=74,
            sex="F",
            risk_note="70 歲以上高齡患者，系統自動套用 450 mg/m^2 上限",
        ),
    ]
    db.add_all(patients)
    db.flush()

    # 3. 體位紀錄（P004 刻意設定為 65 天前量測以觸發體位過期警示）
    bsa_p1 = calc.calculate(160.0, 56.0)
    bsa_p2 = calc.calculate(172.0, 74.0)
    bsa_p3 = calc.calculate(158.0, 62.0)
    bsa_p4 = calc.calculate(175.0, 72.0)
    bsa_p6 = calc.calculate(155.0, 54.0)

    measurements = [
        BodyMeasurement(
            measurement_id="M001",
            patient_id="P001",
            measured_date=(today - timedelta(days=10)).isoformat(),
            height_cm=160.0,
            weight_kg=56.0,
            bsa=bsa_p1,
            formula_used="Mosteller",
        ),
        BodyMeasurement(
            measurement_id="M002",
            patient_id="P002",
            measured_date=(today - timedelta(days=7)).isoformat(),
            height_cm=172.0,
            weight_kg=74.0,
            bsa=bsa_p2,
            formula_used="Mosteller",
        ),
        BodyMeasurement(
            measurement_id="M003",
            patient_id="P003",
            measured_date=(today - timedelta(days=12)).isoformat(),
            height_cm=158.0,
            weight_kg=62.0,
            bsa=bsa_p3,
            formula_used="Mosteller",
        ),
        BodyMeasurement(
            measurement_id="M004",
            patient_id="P004",
            measured_date=(today - timedelta(days=65)).isoformat(),
            height_cm=175.0,
            weight_kg=72.0,
            bsa=bsa_p4,
            formula_used="Mosteller",
        ),
        BodyMeasurement(
            measurement_id="M005",
            patient_id="P006",
            measured_date=(today - timedelta(days=5)).isoformat(),
            height_cm=155.0,
            weight_kg=54.0,
            bsa=bsa_p6,
            formula_used="Mosteller",
        ),
    ]
    db.add_all(measurements)
    db.flush()

    # 4. 歷史給藥紀錄（依指導單張建議：每隔 21 天給予 60–75 mg/m^2）
    raw_admins = [
        # P001 (52歲): 4 次 DOX 100 mg (~63.4 mg/m^2) -> 253.56 mg/m^2 (SAFE)
        ("A001", "P001", "DOX", 90, 100.0, bsa_p1),
        ("A002", "P001", "DOX", 69, 100.0, bsa_p1),
        ("A003", "P001", "DOX", 48, 100.0, bsa_p1),
        ("A004", "P001", "DOX", 27, 100.0, bsa_p1),
        # P002 (64歲): 7 次 DOX 130 mg (~69.1 mg/m^2) -> 483.98 mg/m^2 (WARNING / 550)
        ("A005", "P002", "DOX", 150, 130.0, bsa_p2),
        ("A006", "P002", "DOX", 129, 130.0, bsa_p2),
        ("A007", "P002", "DOX", 108, 130.0, bsa_p2),
        ("A008", "P002", "DOX", 87, 130.0, bsa_p2),
        ("A009", "P002", "DOX", 66, 130.0, bsa_p2),
        ("A010", "P002", "DOX", 45, 130.0, bsa_p2),
        ("A011", "P002", "DOX", 24, 130.0, bsa_p2),
        # P003 (58歲): 5 次 DOX 120 mg + 3 次 EPI 160 mg -> 558.67 mg/m^2 (HIGH / 550)
        ("A012", "P003", "DOX", 170, 120.0, bsa_p3),
        ("A013", "P003", "DOX", 149, 120.0, bsa_p3),
        ("A014", "P003", "DOX", 128, 120.0, bsa_p3),
        ("A015", "P003", "DOX", 107, 120.0, bsa_p3),
        ("A016", "P003", "DOX", 86, 120.0, bsa_p3),
        ("A017", "P003", "EPI", 65, 160.0, bsa_p3),
        ("A018", "P003", "EPI", 44, 160.0, bsa_p3),
        ("A019", "P003", "EPI", 23, 160.0, bsa_p3),
        # P004 (45歲, 個人化 250): 3 次 DOX 135 mg -> 216.48 mg/m^2 (WARNING / 250)
        ("A020", "P004", "DOX", 100, 135.0, bsa_p4),
        ("A021", "P004", "DOX", 79, 135.0, bsa_p4),
        ("A022", "P004", "DOX", 58, 135.0, bsa_p4),
        # P006 (74歲, 自動套用 450): 6 次 DOX 100 mg (~65.6) -> 393.48 (WARNING / 450)
        ("A023", "P006", "DOX", 130, 100.0, bsa_p6),
        ("A024", "P006", "DOX", 109, 100.0, bsa_p6),
        ("A025", "P006", "DOX", 88, 100.0, bsa_p6),
        ("A026", "P006", "DOX", 67, 100.0, bsa_p6),
        ("A027", "P006", "DOX", 46, 100.0, bsa_p6),
        ("A028", "P006", "DOX", 25, 100.0, bsa_p6),
    ]

    admins = [
        Administration(
            admin_id=admin_id,
            patient_id=pid,
            drug_code=code,
            admin_date=(today - timedelta(days=days_ago)).isoformat(),
            dose_mg=dose_mg,
            bsa_used=bsa,
            equiv_dose_mg_m2=calculate_equivalent_dose(
                dose_mg,
                bsa,
                drug_factors[code],
            ),
        )
        for admin_id, pid, code, days_ago, dose_mg, bsa in raw_admins
    ]
    db.add_all(admins)
    db.commit()


def main() -> None:
    """Initialize tables and load default clinical seed data."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)
    print("Seed data loaded successfully into anthracycline.db")


if __name__ == "__main__":
    main()