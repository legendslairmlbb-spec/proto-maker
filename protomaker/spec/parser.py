"""Ide bebas -> spesifikasi terstruktur, plus pertanyaan klarifikasi yang memang perlu.

Parser aturan selalu berjalan, jadi sistem tetap berfungsi tanpa LLM. Bila LLM
aktif, hasilnya digabung: LLM boleh menambah fungsi dan merapikan nama, tetapi
angka yang tertulis jelas di kalimat pengguna tetap diambil dari teks aslinya.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from .. import config, llm
from .schema import FUNCTION_LABEL, Dims, Function, Spec

NUM = r"(\d+(?:[.,]\d+)?)"

# Urutan tidak penting; setiap fungsi dicek sendiri-sendiri.
KEYWORDS: dict[str, str] = {
    "airflow": r"\bkipas\w*|\bfan\b|\bblower\b|\bexhaust\b|\b\w*(?:sedot|nyedot|hisap|isap) (?:asap|debu|udara)|(?:penyaring|pembersih|pemurni|penyegar) udara|air purifier|sirkulasi udara|\bpeng?hembus\w*|\bpengering\w*|\bventilasi\b|\bpendingin (?:laptop|hp|ruang\w*)",
    "light": r"\blampu\b|\bsenter\b|\bpenerangan\b|\blentera\b|\bled\b|lampu tidur|lampu belajar|\blamp\b|\blight\b",
    "sound": r"\bspeaker\b|\bspiker\b|\bmusik\b|\b(?:pengeras|kotak) suara\b|\bbluetooth audio\b",
    "alarm": r"\balarm\b|\bbuzzer\b|\bsirine\b|\bbunyi\b|\bberbunyi\b|\bbel\b|\bperingatan suara\b",
    "display": r"\blayar\w*|\bdisplay\b|\blcd\b|\boled\b|\bmenampil\w*|\btampil\w*|\bpenampil\w*",
    "temp_humidity": r"\bsuhu\b|\bkelemba[bp]an\b(?!\s+tanah)|\btermometer\b|\bthermometer\b|\b(?:termo|thermo)?h[iy]gro\w*|\btemperatur\w*\b|\binkubator\b|\bhumidity\b",
    "temp_probe": r"suhu (?:air|cairan|kolam|akuarium|aquarium|kopi|minuman)|\bakuarium\b.*\bsuhu\b",
    "motion": r"\bgerak\w*|(?:orang|sesuatu|ada yang) bergerak|\bpir\b|\bmotion\b|\bmaling\b|orang (?:lewat|masuk|mendekat)",
    "distance": r"\bjarak\b|\bultraso\w+\b|(?:tinggi|level|ketinggian|permukaan) air|\bbanjir\b|air (?:naik|meluap|penuh)|(?:isi|air) (?:tangki|toren|tandon|sumur|sungai|bak)|\bparkir\b|tanpa sentuh|tangan (?:mendekat|didekatkan)",
    "soil_moisture": r"\btanah\b|\btanaman\b|\bpot\b|\bsoil\b|\b\w*(?:siram|nyiram)\w*\b",
    "gas": r"kualitas udara|\bpolusi\b|\bkebocoran gas\b|\bgas (?:\w+ )?bocor\b|\blpg\b|\belpiji\b|\bsensor (?:gas|asap)\b|(?:deteksi|pendeteksi|detektor|detector|alarm|monitor|pemantau) (?:kebocoran )?(?:gas|asap)|\bco2\b",
    "light_level": r"sensor cahaya|(?:saat|ketika|kalau|jika|bila) gelap|\bldr\b|\blux\b|intensitas cahaya|(?:otomatis|sendiri)\W+(?:\w+\W+){0,2}malam|(?:nyala|menyala|hidup)\W+(?:sendiri |otomatis )?(?:saat |di |pada |kalau |waktu )?malam",
    "pump": r"\bpompa\w*|\b\w*(?:siram|nyiram)\w*\b|\bdispenser\b|\b\w*(?:semprot|nyemprot)\w*\b|air mancur",
    "servo": r"\bservo\b|buka[ -]?tutup|tempat sampah|tong sampah|pemberi (?:pakan|makan)|(?:tempat|wadah|dispenser) (?:makan|pakan)\w*|(?:pakan|makan) (?:kucing|anjing|ikan|ayam|burung|hewan|ternak)|\bfeeder\b|pintu otomatis",
    "relay": r"\brelay\b|stop ?kontak pintar|saklar (?:pintar|wifi|otomatis|lampu rumah)|(?:menyalakan|mematikan) (?:lampu|alat|peralatan) (?:rumah|220)",
    "button": r"\btombol\b|\bpush button\b",
}
UNSUPPORTED: dict[str, str] = {
    r"\bremote\b|remot kontrol|pengendali jarak jauh": "Kendali remote",
    r"atur(?:an)? kecepatan|pengatur kecepatan|(?:beberapa|\d) (?:tingkat |level )?kecepatan": "Pengatur kecepatan bertingkat",
    r"berputar kiri|oscillat|menoleh|swing": "Kepala berputar kiri-kanan",
    r"\bkamera\b|\bcctv\b": "Kamera",
    r"\bgps\b": "Pelacak GPS",
    r"pemanas|\bheater\b|kompor|setrika": "Elemen pemanas",
    r"\bdrone\b|\brobot\b|roda|\bmobil\b": "Kendaraan atau robot beroda",
    r"\bfreezer\b|\bkulkas\b|\bpeltier\b|\bpendingin air\b": "Pendingin kompresor atau peltier",
}


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def parse_money(t: str) -> int | None:
    words = r"(?:budget|bujet|anggaran|biaya|modal|dana|harga|ongkos)\w*\s*(?:nya\s*)?(?:maks\w*\.?|sekitar|cuma|hanya|di bawah|kurang dari|segitu|=|:)?\s*"
    for m in re.finditer(rf"(rp\s*\.?\s*|{words})?(\d{{1,3}}(?:\.\d{{3}})+|\d+(?:,\d+)?)\s*(juta|jt|ribu|rb|k)?(?:an)?\b(?!\s*(?:mah|jam|lux|rpm|liter|ml|mm|cm|v\b|w\b))", t):
        prefix, num, unit = m.groups()
        if not (prefix or unit or "." in num):                # "200.000" tanpa kata apa pun pun hampir pasti uang
            continue
        value = float(num.replace(".", "").replace(",", "."))
        value *= {"juta": 1e6, "jt": 1e6, "ribu": 1e3, "rb": 1e3, "k": 1e3}.get(unit or "", 1)
        if 10_000 <= value <= 100_000_000:
            return int(value)
    return None


def parse_dims(t: str) -> tuple[Dims | None, float | None]:
    """Hasil: (batas ukuran luar, ukuran kipas dalam mm bila disebut)."""
    fan = None
    m = re.search(rf"(?:kipas|fan)\D{{0,14}}{NUM}\s*(cm|mm)\b(?!\s*x)", t)
    if m:
        v = _f(m.group(1)) * (10 if m.group(2) == "cm" else 1)
        if 25 <= v <= 200:
            fan = v
    if fan is None and re.search(r"\bkipas\b|\bfan\b|\bblower\b|\bexhaust\b", t):      # "kipas exhaust box router ... 80mm"
        for m in re.finditer(rf"(\w+\W+)?(?<![\dx.,]){NUM}\s*(cm|mm)\b(?!\s*x)", t):
            v = _f(m.group(2)) * (10 if m.group(3) == "cm" else 1)
            if v in (40, 60, 80, 92, 120, 140) and not re.match(r"maks|max|ukuran|besar|dari|bawah|tinggi|lebar|panjang", (m.group(1) or "").strip()):
                fan = v
                break
    m = re.search(rf"{NUM}\s*(?:cm|mm)?\s*x\s*{NUM}\s*(?:cm|mm)?(?:\s*x\s*{NUM})?\s*(cm|mm)\b", t)
    if m:
        k = 10 if m.group(4) == "cm" else 1
        w, h = _f(m.group(1)) * k, _f(m.group(2)) * k
        d = _f(m.group(3)) * k if m.group(3) else max(w, h)
        try:
            return Dims(w=w, h=h, d=d), fan
        except ValidationError:
            return None, fan
    m = re.search(rf"(?:ma(?:x|k|ks|ksimal|ksimum)\b\.?|paling besar|tidak lebih dari|kurang dari|di bawah|ukuran)\s*(?:ukuran\s*|tinggi\s*|lebar\s*|panjang\s*)?(?:nya\s*)?{NUM}\s*(cm|mm)\b", t)
    if m:
        v = _f(m.group(1)) * (10 if m.group(2) == "cm" else 1)
        if m.group(0).startswith("ukuran") and re.search(r"kipas|fan", t) and v in (40, 60, 80, 92, 120, 140):
            return None, v                                    # "kipas ... ukuran 120 mm" menyebut diameter kipas, bukan batas casing
        if 40 <= v <= 600:
            return Dims(w=v, h=v, d=v), fan if fan != v else None
    return None, fan


def _title(idea: str, functions: list[Function], sources: list[str]) -> str:
    """Nama proyek dari kalimat pengguna: ambil frasa benda sebelum keterangan tambahan."""
    text = re.sub(r"\s+", " ", idea.strip())
    text = re.sub(r"^(?:tolong\s+|saya\s+|aku\s+|mau\s+|ingin\s+|pengen\s+|bikin(?:kan)?\s+|buat(?:kan)?\s+|rancang(?:kan)?\s+|desain(?:kan)?\s+|sebuah\s+|alat\s+untuk\s+)+", "", text, flags=re.I)
    head = re.split(r"[,.;:\n(]|\s(?:yang|dengan|untuk|bisa|dan bisa|kalau|jika|bila|saat|ketika|dari|buka tutup|ukuran|maks\w*|budget|anggaran|supaya|agar|pakai|menggunakan|dicetak|tahan|harga)\s", text, maxsplit=1)[0]
    words = head.split()[:7]
    name = " ".join(words).strip(" -")
    if len(name) < 4 and functions:
        name = FUNCTION_LABEL[functions[0].kind]
    return (name[:1].upper() + name[1:])[:80] or "Produk baru"


def parse_rules(idea: str) -> tuple[Spec, set[str]]:
    """Hasil: spesifikasi dan himpunan kolom yang benar-benar disebut pengguna."""
    t = " " + re.sub(r"\s+", " ", idea.lower()) + " "
    t = re.sub(r"\b(\w{3,}?)nya\b", r"\1", t)                  # "tanahnya basah" dibaca sama dengan "tanah basah"
    given: set[str] = set()
    plain = re.sub(r"mati lampu|lampu mati|listrik padam", " ", t)      # keadaan pemakaian, bukan fungsi lampu
    kinds = [k for k, pat in KEYWORDS.items() if re.search(pat, plain)]

    # ---- bereskan tumpang tindih makna ----
    if "temp_probe" in kinds and "temp_humidity" in kinds and not re.search(r"kelemba[bp]an|ruang|kamar", t):
        kinds.remove("temp_humidity")
    if "sound" in kinds and "alarm" in kinds and not re.search(r"\balarm\b|\bbuzzer\b|\bsirine\b", t):
        kinds.remove("alarm")
    if "light" in kinds and re.search(r"lampu (?:indikator|led indikator)", t) and len(kinds) > 1:
        kinds.remove("light")
    if "light" in kinds and "relay" in kinds:
        kinds.remove("light")
    if "airflow" in kinds and "gas" in kinds and re.search(r"penyedot asap|hisap asap", t) and not re.search(r"sensor|deteksi", t):
        kinds.remove("gas")
    if "soil_moisture" in kinds and re.search(r"lampu tanaman|grow light", t):
        kinds.remove("soil_moisture")
    if "pump" in kinds and "distance" not in kinds and re.search(r"hand sanitizer|sabun|sanitizer", t):
        kinds.append("distance")
        kinds = [k for k in kinds if k != "soil_moisture"]
    if "servo" in kinds and re.search(r"sampah", t) and "distance" not in kinds:
        kinds.append("distance")
    # Alat ukur tanpa keluaran apa pun tidak berguna, jadi layar ditambahkan.
    sensing = {"temp_humidity", "temp_probe", "distance", "gas", "soil_moisture", "light_level"} & set(kinds)
    acting = {"display", "alarm", "pump", "relay", "light", "airflow", "servo", "sound"} & set(kinds)
    assumptions: list[str] = []
    if sensing and not acting:
        kinds.append("display")
        assumptions.append("Hasil ukur ditampilkan di layar OLED kecil.")

    dims, fan_mm = parse_dims(t)
    functions: list[Function] = []
    for k in KEYWORDS:
        if k not in kinds:
            continue
        params: dict[str, Any] = {}
        if k == "airflow":
            small = re.search(r"\bmini\b|\bkecil\b|genggam|\bsaku\b|\bmungil\b", t)
            params["size_mm"] = fan_mm or (80 if small or (dims and min(dims.w, dims.h) < 125) else 120)
            if fan_mm:
                given.add("fan_size")
        if k == "sound":
            params["channels"] = 2 if re.search(r"stereo|dua speaker|2 speaker", t) or not re.search(r"\bmono\b|\bmini\b", t) else 1
        if k == "gas" and re.search(r"\blpg\b|\belpiji\b|\bbocor\w*|\bkebocoran\b|gas (?:dapur|masak|alam)|\basap\b", t):
            params["target"] = "combustible"                     # LPG dan asap: MQ-2, bukan MQ-135
        functions.append(Function(kind=k, params=params))

    # ---- sumber daya ----
    no_battery = re.search(r"tanpa baterai|tidak pakai baterai", t)
    solar = bool(re.search(r"\bsurya\b|\bmatahari\b|\bsolar\b", t))
    battery = bool(re.search(r"\bbaterai\b|\bbatre\b|\bbattery\b|portab\w+|isi ulang|\brechargeable\b|di ?cas\b|\bcas\b|tanpa kabel|\bwireless\b|genggam|\bcamping\b|\bkemah\b|dibawa|mati lampu|darurat", t)) and not no_battery
    usb = bool(re.search(r"\busb\b|\bpower ?bank\b|type[ -]?c|tipe[ -]?c", t))
    adaptor = bool(re.search(r"\badaptor\b|\badapter\b|colok listrik|\bpln\b|listrik rumah|\b220\s*v", t))
    if adaptor and re.search(r"(?:adaptor|adapter)\D{0,8}5\s*v(?:olt)?\b|charger hp", t):      # adaptor 5 V sama dengan charger HP: lewat port USB-C
        adaptor, usb = False, True
        if "usb" not in t:
            assumptions.append("Adaptor 5 V dicolok lewat port USB-C.")
    sources: list[str] = []
    if solar:
        sources += ["solar"] + ([] if no_battery else ["battery"])
        if not battery and not no_battery:
            assumptions.append("Energi surya disimpan di baterai Li-ion supaya tetap menyala saat mendung.")
    if battery and "battery" not in sources:
        sources.append("battery")
    if usb or "battery" in sources:
        sources.append("usb")
    if adaptor and "battery" not in sources:
        sources.append("adaptor")
    if not sources:
        sources = ["usb"]
        assumptions.append("Daya dari port USB-C 5 V.")
    else:
        given.add("sources")

    m = re.search(rf"(?<!tiap )(?<!per ){NUM}\s*(jam|hari)\b", t)
    hours = _f(m.group(1)) * (24 if m.group(2) == "hari" else 1) if m else 0
    runtime = hours if 0.5 <= hours <= 240 else None
    if runtime:
        given.add("runtime")

    outdoor = re.search(r"luar ruang\w*|\boutdoor\b|\btaman\b|\bkebun\b|\bhalaman\b|\batap\b|tahan (?:air|hujan|cuaca)|kena hujan|\bsawah\b|\bcamping\b|\bkemah\b", t)
    indoor = re.search(r"dalam ruang\w*|\bindoor\b|\bkamar\b|\bmeja\b|\bkantor\b|\bdapur\b|\brumah\b|\bkost?\b|\bruang\w*\b", t)
    if outdoor or indoor:
        given.add("environment")

    if re.search(r"laser ?cut\w*|\bakrilik\b|\bmdf\b|\btriplek\b", t):
        fabrication = "laser_cut"
        given.add("fabrication")
    elif re.search(r"rakit manual|tanpa printer|box jadi|kotak jadi", t):
        fabrication = "3d_print"
        given.add("fabrication")
        assumptions.append("Rakit manual belum punya jalur sendiri. Casing disiapkan untuk cetak 3D, yang bisa dikerjakan jasa cetak.")
    else:
        fabrication = "3d_print"
        if re.search(r"3d ?print\w*|print 3d|cetak 3d|dicetak|printer 3d", t):
            given.add("fabrication")
    material = "PLA" if re.search(r"\bpla\b", t) else "PETG" if re.search(r"\bpetg\b", t) else config.settings()["printer"]["material"]
    wall = re.search(r"\bdinding\b|\btembok\b|tempel di|\bdigantung\b", t)

    if dims:
        given.add("size")
    budget = parse_money(t)
    if budget:
        given.add("budget")

    portable = battery or bool(re.search(r"portab\w+|dibawa|genggam", t))
    spec = Spec(
        name=_title(idea, functions, sources), summary=re.sub(r"\s+", " ", idea.strip())[:600], functions=functions, sources=sources, runtime_h=runtime,
        environment="outdoor" if outdoor else "indoor", portable=portable, pose="wall" if wall else "standing", max_dims=dims, budget=budget,
        fabrication=fabrication, material=material if material in ("PLA", "PETG") else "PETG",
        wifi=bool(re.search(r"\bwi-?fi\b|\biot\b|\baplikasi\b|\bblynk\b|\btelegram\b|\binternet\b|\bnotif\w*\b|(?:ke|dari|lewat|via|di|pakai|dengan) (?:hp|ponsel|handphone|smartphone)|\bwhatsapp\b", t)),
        handle=bool(re.search(r"pegangan|gagang|\bhandle\b|ditenteng|dijinjing", t)) or bool(portable and "airflow" in kinds and not re.search(r"\bmini\b|\bkecil\b", t)),
        unsupported=[label for pat, label in UNSUPPORTED.items() if re.search(pat, t)], assumptions=assumptions,
    )
    return spec, given


# ---------------------------------------------------------------- klarifikasi

def always_on(spec: Spec) -> bool:
    """Alat pemantau harus hidup terus. Kipas, lampu, speaker, dan alat ukur genggam hanya dinyalakan saat dipakai."""
    if spec.has("airflow", "light", "sound"):
        return False
    t = spec.summary.lower()
    if re.search(r"genggam|\bsaku\b|alat (?:ukur|cek)|\bpengukur\b|\bmeteran\b", t) and not re.search(r"otomatis|\balarm\b|pantau|monitor|deteksi|notif", t):
        return False
    return spec.wifi or spec.has("motion", "distance", "soil_moisture", "gas", "temp_humidity", "temp_probe", "light_level", "alarm")


def questions(spec: Spec, given: set[str]) -> list[dict[str, Any]]:
    """Paling banyak tiga pertanyaan, dan hanya untuk hal yang mengubah hasil."""
    qs: list[dict[str, Any]] = []
    battery = "battery" in spec.sources
    if "size" not in given:
        base = 200 if spec.has("airflow") else 150
        qs.append({
            "id": "size", "title": "Seberapa besar boleh jadinya?", "why": "Menentukan ukuran casing dan apakah muat di printer.",
            "options": [
                {"value": "120", "label": "Sekitar 12 cm", "note": "Muat di satu tangan"},
                {"value": str(base), "label": f"Sampai {base // 10} cm", "note": "Nyaman di meja"},
                {"value": "free", "label": "Bebas", "note": "Ikut kebutuhan komponen"},
            ], "default": str(base),
        })
    if battery and "runtime" not in given and always_on(spec):
        qs.append({
            "id": "runtime", "title": "Berapa lama harus bertahan tanpa dicas?", "why": "Alat pemantau menyala terus, jadi ini menentukan jumlah baterai dan ukuran panel surya.",
            "options": [
                {"value": "24", "label": "1 hari", "note": "Melewati satu malam" if "solar" in spec.sources else "Dicas setiap hari"},
                {"value": "48", "label": "2 hari", "note": "Cadangan saat mendung" if "solar" in spec.sources else "Dicas dua hari sekali"},
                {"value": "72", "label": "3 hari", "note": "Paling besar dan berat"},
            ], "default": "24",
        })
    elif battery and "runtime" not in given:
        qs.append({
            "id": "runtime", "title": "Berapa lama harus menyala sekali cas?", "why": "Menentukan jumlah baterai dan ukuran panel surya.",
            "options": [
                {"value": "3", "label": "3 jam", "note": "Paling ringan dan murah"},
                {"value": "5", "label": "5 jam", "note": "Setengah hari pemakaian"},
                {"value": "8", "label": "8 jam", "note": "Semalaman, baterai lebih banyak"},
            ], "default": "5",
        })
    if "environment" not in given:
        qs.append({
            "id": "environment", "title": "Dipakai di mana?", "why": "Menentukan bahan, lubang udara, dan cara kabel masuk.",
            "options": [
                {"value": "indoor", "label": "Dalam ruangan", "note": "Meja, kamar, kantor"},
                {"value": "outdoor", "label": "Luar ruangan", "note": "Bisa kena panas dan cipratan"},
            ], "default": spec.environment,
        })
    if "fabrication" not in given:
        qs.append({
            "id": "fabrication", "title": "Casing mau dibuat dengan apa?", "why": "Menentukan bentuk casing dan berkas yang dihasilkan.",
            "options": [
                {"value": "3d_print", "label": "3D print", "note": "Punya printer atau pakai jasa cetak"},
                {"value": "laser_cut", "label": "Laser cut", "note": "Panel akrilik atau MDF 3 mm"},
            ], "default": "3d_print",
        })
    return qs[:3]


def apply_answers(spec: Spec, answers: dict[str, str], asked: list[dict[str, Any]]) -> Spec:
    data = spec.model_dump()
    notes = list(data["assumptions"])
    for q in asked:
        raw = answers.get(q["id"])
        value = raw if raw not in (None, "") else q["default"]
        if raw in (None, ""):
            label = next((o["label"] for o in q["options"] if o["value"] == value), value)
            notes.append(f"{q['title']} Dijawab otomatis: {label}.")
        if q["id"] == "size":
            data["max_dims"] = None if value == "free" else {"w": float(value), "h": float(value), "d": float(value)}
            fan = next((f for f in data["functions"] if f["kind"] == "airflow"), None)
            if fan and value != "free" and float(value) < 135 and fan["params"].get("size_mm", 120) > 92:
                fan["params"]["size_mm"] = 80
        elif q["id"] == "runtime":
            data["runtime_h"] = float(value)
        elif q["id"] in ("environment", "fabrication"):
            data[q["id"]] = value
    data["assumptions"] = notes
    return Spec(**data)


# ---------------------------------------------------------------- pintu masuk

LLM_SYSTEM = """Anda mengubah ide produk elektronika DC sederhana menjadi JSON. Balas HANYA satu objek JSON tanpa penjelasan.
Kolom:
- name: nama produk singkat, bahasa Indonesia, maksimal 6 kata
- summary: satu kalimat yang menjelaskan apa yang dilakukan produk
- functions: daftar dari {kinds}
- sources: daftar dari ["solar","battery","usb","adaptor"]
- environment: "indoor" atau "outdoor"
- pose: "standing" atau "wall"
- wifi: true bila perlu koneksi internet atau aplikasi ponsel
- unsupported: daftar kebutuhan pengguna yang tidak tercakup oleh functions
Pilih fungsi sesedikit mungkin yang benar-benar diperlukan. Jangan mengarang angka."""


def parse(idea: str) -> dict[str, Any]:
    idea = idea.strip()
    if len(idea) < 8:
        raise ValueError("Ceritakan idenya sedikit lebih panjang, minimal satu kalimat pendek")
    spec, given = parse_rules(idea)
    engine = "rules"
    if llm.enabled():
        try:
            out = llm.ask_json(LLM_SYSTEM.replace("{kinds}", ", ".join(FUNCTION_LABEL)), idea)
            spec = _merge_llm(spec, out, given)
            engine = "llm"
        except llm.LLMError as e:
            spec.assumptions.append(f"LLM tidak dipakai kali ini ({e}). Spesifikasi dibaca dengan aturan bawaan.")
    return {"spec": spec, "given": sorted(given), "questions": questions(spec, given), "engine": engine}


def _merge_llm(spec: Spec, out: dict[str, Any], given: set[str]) -> Spec:
    data = spec.model_dump()
    have = {f["kind"] for f in data["functions"]}
    for kind in out.get("functions") or []:
        kind = kind.get("kind") if isinstance(kind, dict) else kind
        if kind in FUNCTION_LABEL and kind not in have:
            data["functions"].append({"kind": kind, "params": {"size_mm": 120} if kind == "airflow" else {}})
            have.add(kind)
    if isinstance(out.get("name"), str) and 2 <= len(out["name"]) <= 80:
        data["name"] = out["name"].strip()
    if isinstance(out.get("summary"), str) and out["summary"].strip():
        data["summary"] = out["summary"].strip()[:600]
    if "sources" not in given and out.get("sources"):
        picked = [s for s in out["sources"] if s in ("solar", "battery", "usb", "adaptor")]
        if picked:
            data["sources"] = picked + (["usb"] if "battery" in picked and "usb" not in picked else [])
    if "environment" not in given and out.get("environment") in ("indoor", "outdoor"):
        data["environment"] = out["environment"]
    if out.get("pose") in ("standing", "wall"):
        data["pose"] = out["pose"] if data["pose"] == "standing" else data["pose"]
    data["wifi"] = bool(data["wifi"] or out.get("wifi"))
    extra = [str(x)[:80] for x in (out.get("unsupported") or [])][:5]
    data["unsupported"] = list(dict.fromkeys(data["unsupported"] + extra))
    try:
        return Spec(**data)
    except ValidationError:
        return spec
