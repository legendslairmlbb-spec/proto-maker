"""Bentuk baku spesifikasi produk. Semua tahap berikutnya hanya membaca objek ini."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

FunctionKind = Literal[
    "airflow", "light", "sound", "alarm", "display", "temp_humidity", "temp_probe", "motion", "distance",
    "soil_moisture", "gas", "light_level", "pump", "servo", "relay", "button",
]
Source = Literal["solar", "battery", "usb", "adaptor"]

FUNCTION_LABEL: dict[str, str] = {
    "airflow": "Menghembuskan udara",
    "light": "Penerangan LED",
    "sound": "Speaker Bluetooth",
    "alarm": "Alarm bunyi",
    "display": "Layar informasi",
    "temp_humidity": "Ukur suhu dan kelembapan",
    "temp_probe": "Ukur suhu cairan",
    "motion": "Deteksi gerakan",
    "distance": "Ukur jarak atau ketinggian air",
    "soil_moisture": "Ukur kelembapan tanah",
    "gas": "Deteksi gas atau kualitas udara",
    "light_level": "Ukur cahaya sekitar",
    "pump": "Memompa air",
    "servo": "Gerakan buka-tutup",
    "relay": "Saklar beban lewat relay",
    "button": "Tombol kendali",
}
SOURCE_LABEL = {"solar": "Panel surya", "battery": "Baterai isi ulang", "usb": "USB 5 V", "adaptor": "Adaptor listrik"}
FABRICATION_LABEL = {"3d_print": "3D print", "laser_cut": "Laser cut"}
POSE_LABEL = {"standing": "Berdiri di meja", "wall": "Menempel di dinding"}
ENV_LABEL = {"indoor": "Dalam ruangan", "outdoor": "Luar ruangan"}


class Function(BaseModel):
    kind: FunctionKind
    params: dict[str, Any] = Field(default_factory=dict)


class Dims(BaseModel):
    w: float = Field(ge=30, le=600)
    h: float = Field(ge=30, le=600)
    d: float = Field(ge=20, le=600)


class Spec(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    summary: str = Field(default="", max_length=600)
    functions: list[Function] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    runtime_h: float | None = Field(default=None, ge=0.5, le=240)
    environment: Literal["indoor", "outdoor"] = "indoor"
    portable: bool = False
    pose: Literal["standing", "wall"] = "standing"
    max_dims: Dims | None = None
    budget: int | None = Field(default=None, ge=10_000, le=100_000_000)
    fabrication: Literal["3d_print", "laser_cut"] = "3d_print"
    material: Literal["PLA", "PETG"] = "PETG"
    wifi: bool = False
    handle: bool = False
    corner_radius: float = Field(default=10, ge=0, le=30)
    grille: Literal["rings", "honeycomb", "bars"] = "rings"
    body_color: str = "#e9e6df"
    accent_color: str = "#2f3437"
    unsupported: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    @field_validator("body_color", "accent_color")
    @classmethod
    def _hex(cls, v: str) -> str:
        v = v.strip().lower()
        if len(v) != 7 or v[0] != "#" or any(ch not in "0123456789abcdef" for ch in v[1:]):
            raise ValueError("Warna harus berupa kode #rrggbb")
        return v

    def has(self, *kinds: str) -> bool:
        return any(f.kind in kinds for f in self.functions)

    def fn(self, kind: str) -> Function | None:
        return next((f for f in self.functions if f.kind == kind), None)
