"""Seed script to populate realistic clinical test cases into SQLite."""

from datetime import date, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from anthracycline_monitor.core.database import Base, SessionLocal, engine
from anthracycline_monitor.core.security import hash_password
from anthracycline_monitor.domain import (
    MostellerCalculator,
    calculate_equivalent_dose,
)
from anthracycline_monitor.models import (
    Administration,
    AuditLog,
    BodyMeasurement,
    DrugRule,
    Patient,
    UserAccount,
)


def _birth_date_for_age(today: date, years: int) -> str:
    """Compute an ISO birth date that yields the exact given age on today."""
    target_year = today.year - years
    try:
        return today.replace(year=target_year).isoformat()
    except ValueError:
        return date(target_year, 2, 28).isoformat()


def seed_database(db: Session, reset: bool = True) -> None:
    """Populate 5 VGH cardiotoxic drug rules and 6 representative patients."""
    if reset:
        db.execute(delete(AuditLog))
        db.execute(delete(Administration))
        db.execute(delete(BodyMeasurement))
        db.execute(delete(Patient))
        db.execute(delete(DrugRule))
        db.execute(delete(UserAccount))

        users = [
            UserAccount(
                username="dr_chen",
                password_hash=hash_password("123456"),
                display_name="陳醫師",
                role="腫瘤內科主治醫師",
                role_code="physician",
                department="血液腫瘤科",
            ),
            UserAccount(
                username="admin_sys",
                password_hash=hash_password("123456"),
                display_name="系統管理員",
                role="資訊系統管理員",
                role_code="admin",
                department="資訊部",
            ),
        ]
        db.add_all(users)
        db.commit()

    today = date.today()
    calc = MostellerCalculator()

    # 1. 榮總 5 種心臟毒性累積藥物（四級門檻 250 / 400 / 550）
    drugs = [
        DrugRule(
            drug_code="DOX",
            drug_name="Doxorubicin",
            equiv_factor=1.0,
            moderate_limit=250.0,
            high_limit=400.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="EPI",
            drug_name="Epirubicin",
            equiv_factor=0.67,
            moderate_limit=250.0,
            high_limit=400.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="DAU",
            drug_name="Daunorubicin",
            equiv_factor=0.5,
            moderate_limit=250.0,
            high_limit=400.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="IDA",
            drug_name="Idarubicin",
            equiv_factor=5.0,
            moderate_limit=250.0,
            high_limit=400.0,
            max_limit=550.0,
        ),
        DrugRule(
            drug_code="MIT",
            drug_name="Mitoxantrone",
            equiv_factor=10.0,
            moderate_limit=250.0,
            high_limit=400.0,
            max_limit=550.0,
        ),
    ]
    db.add_all(drugs)
    db.flush()

    drug_factors = {drug.drug_code: drug.equiv_factor for drug in drugs}

    # 2. 六位代表性臨床個案（改存出生年月日，由系統即時計算實歲）
    patients = [
        Patient(
            patient_id="P001",
            name="林雅婷",
            birth_date=_birth_date_for_age(today, 52),
            sex="F",
        ),
        Patient(
            patient_id="P002",
            name="陳建宏",
            birth_date=_birth_date_for_age(today, 64),
            sex="M",
        ),
        Patient(
            patient_id="P003",
            name="張淑芬",
            birth_date=_birth_date_for_age(today, 58),
            sex="F",
        ),
        Patient(
            patient_id="P004",
            name="王志明",
            birth_date=_birth_date_for_age(today, 45),
            sex="M",
            custom_moderate_limit=150.0,
            custom_high_limit=200.0,
            custom_max_limit=250.0,
            risk_note="曾接受胸部放射治療，個人化上限調降至 250 mg/m^2",
        ),
        Patient(
            patient_id="P005",
            name="劉明哲",
            birth_date=_birth_date_for_age(today, 62),
            sex="M",
            risk_note="新收案，尚未登錄身高體重",
        ),
        Patient(
            patient_id="P006",
            name="吳秀蘭",
            birth_date=_birth_date_for_age(today, 74),
            sex="F",
            risk_note="70 歲以上高齡患者，系統自動套用 450 mg/m^2 上限",
        ),
    ]
    db.add_all(patients)
    db.flush()

    # 3. 體位紀錄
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

    # 4. 歷史給藥紀錄（單次劑量依指導單張 60–75 mg/m^2）
    raw_admins = [
        ("A001", "P001", "DOX", 90, 100.0, bsa_p1),
        ("A002", "P001", "DOX", 69, 100.0, bsa_p1),
        ("A003", "P001", "DOX", 48, 100.0, bsa_p1),
        ("A004", "P001", "DOX", 27, 100.0, bsa_p1),
        ("A005", "P002", "DOX", 150, 130.0, bsa_p2),
        ("A006", "P002", "DOX", 129, 130.0, bsa_p2),
        ("A007", "P002", "DOX", 108, 130.0, bsa_p2),
        ("A008", "P002", "DOX", 87, 130.0, bsa_p2),
        ("A009", "P002", "DOX", 66, 130.0, bsa_p2),
        ("A010", "P002", "DOX", 45, 130.0, bsa_p2),
        ("A011", "P002", "DOX", 24, 130.0, bsa_p2),
        ("A012", "P003", "DOX", 170, 120.0, bsa_p3),
        ("A013", "P003", "DOX", 149, 120.0, bsa_p3),
        ("A014", "P003", "DOX", 128, 120.0, bsa_p3),
        ("A015", "P003", "DOX", 107, 120.0, bsa_p3),
        ("A016", "P003", "DOX", 86, 120.0, bsa_p3),
        ("A017", "P003", "EPI", 65, 160.0, bsa_p3),
        ("A018", "P003", "EPI", 44, 160.0, bsa_p3),
        ("A019", "P003", "EPI", 23, 160.0, bsa_p3),
        ("A020", "P004", "DOX", 100, 135.0, bsa_p4),
        ("A021", "P004", "DOX", 79, 135.0, bsa_p4),
        ("A022", "P004", "DOX", 58, 135.0, bsa_p4),
        ("A023", "P006", "DOX", 130, 105.0, bsa_p6),
        ("A024", "P006", "DOX", 109, 105.0, bsa_p6),
        ("A025", "P006", "DOX", 88, 105.0, bsa_p6),
        ("A026", "P006", "DOX", 67, 105.0, bsa_p6),
        ("A027", "P006", "DOX", 46, 105.0, bsa_p6),
        ("A028", "P006", "DOX", 25, 105.0, bsa_p6),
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
            status="ACTIVE",
            ordered_by="dr_chen",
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
