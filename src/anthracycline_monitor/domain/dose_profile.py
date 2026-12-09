"""Immutable dose records and cumulative dose profile using Dunder Methods."""

from __future__ import annotations

from collections import namedtuple

DoseRecord = namedtuple(
    "DoseRecord",
    ["admin_date", "drug_name", "dose_mg", "bsa_used", "equiv_dose_mg_m2"],
)


class CumulativeDoseProfile:
    """Represent a patient's cumulative anthracycline exposure profile."""

    def __init__(
        self,
        patient_id: str,
        records: list[DoseRecord] | None = None,
    ) -> None:
        self.patient_id = patient_id
        # 避免使用可變物件作為預設參數，並複製清單避免外部意外修改
        self.records: list[DoseRecord] = list(records) if records is not None else []

    @property
    def total_equiv_dose(self) -> float:
        """Return total Doxorubicin-equivalent cumulative dose (mg/m^2)."""
        return round(sum(r.equiv_dose_mg_m2 for r in self.records), 2)

    def __len__(self) -> int:
        """Return the number of recorded administrations."""
        return len(self.records)

    def __str__(self) -> str:
        """Readable clinical summary for end users."""
        return (
            f"[病人 {self.patient_id}] "
            f"給藥次數: {len(self)} 次 | "
            f"累積等效劑量: {self.total_equiv_dose:.2f} mg/m^2"
        )

    def __repr__(self) -> str:
        """Unambiguous developer representation for debugging."""
        return (
            f"CumulativeDoseProfile("
            f"patient_id={self.patient_id!r}, "
            f"records={self.records!r})"
        )

    def __eq__(self, other: object) -> bool:
        """Compare two profiles by patient_id and exact record sequence."""
        if not isinstance(other, CumulativeDoseProfile):
            return False
        return self.patient_id == other.patient_id and self.records == other.records

    def __add__(
        self,
        other: DoseRecord | CumulativeDoseProfile,
    ) -> CumulativeDoseProfile:
        """Return a new profile with an added DoseRecord or merged profile."""
        if isinstance(other, DoseRecord):
            return CumulativeDoseProfile(
                patient_id=self.patient_id,
                records=[*self.records, other],
            )
        if isinstance(other, CumulativeDoseProfile):
            if self.patient_id != other.patient_id:
                raise ValueError("Cannot merge profiles from different patients.")
            return CumulativeDoseProfile(
                patient_id=self.patient_id,
                records=[*self.records, *other.records],
            )
        return NotImplemented
