"""Panduan rakit yang diturunkan dari graph rangkaian dan parameter CAD.

Setiap langkah membawa data untuk gambarnya: benda mana yang tampak, mana yang
disorot, dan dari arah mana dilihat. Kalimatnya selalu memakai nama komponen dan
pin dari graph, jadi panduan tidak bisa berbeda dari rangkaian yang divalidasi.
"""

from __future__ import annotations

from typing import Any

from ..cad.assembly import LABELS
from ..cad.verify import num
from ..circuit.graph import Circuit
from ..registry import SOURCE_LABEL, measures, registry, size_text
from ..spec.schema import Spec

PHASES = ("Persiapan", "Pasang komponen", "Sambung kabel", "Uji", "Tutup dan pakai")
SIDE = {"right": "kanan", "left": "kiri", "top": "atas", "bottom": "bawah", "back": "belakang", "front": "depan"}


def _low(s: str) -> str:
    return s if s[:2].isupper() else s[0].lower() + s[1:]


def measure_list(circuit: Circuit, cells: str | None) -> list[dict[str, Any]]:
    """Komponen yang harus diukur begitu barangnya datang. Yang bersumber dari datasheet ikut, karena modul klon sering berbeda satu dua milimeter."""
    out, seen = [], set()
    for n in circuit.nodes.values():
        c = n.comp
        if c["id"] in seen or c["dims_source"] in ("measured", "standard") or not c["measure"] or c["mount"]["type"] == "external":
            continue
        seen.add(c["id"])
        thread = any(m["key"] == "hole" for m in measures(c))
        out.append({"component_id": c["id"], "name": c["name"], "point": c["name"] + (", diameter ulir" if thread else ""), "expected": f"{size_text(c) or ' × '.join(num(v) for v in c['dims'].values())} mm", "measure": c["measure"], "source": SOURCE_LABEL[c["dims_source"]]})
    return out


def tools(P: dict[str, Any], circuit: Circuit) -> list[str]:
    t = ["Solder dan timah", "Multimeter", "Obeng plus kecil", "Tang potong", "Jangka sorong", "Korek atau heat gun untuk selongsong bakar"]
    if any(r["kind"] == "fan" for r in P["components"]):
        t.append("Tang kecil atau kunci pas 7 mm untuk mur M4")
    if any(r["kind"] == "nut" for r in P["components"]):
        t.append("Kunci pas untuk mur panel")
    if P["meta"]["method"] == "laser_cut":
        t += ["Lem akrilik", "Double tape busa 2,5 mm"]
    else:
        t.append("Lem tembak")
    if any(n.set_v for n in circuit.nodes.values()):
        t.append("Obeng minus halus untuk trimpot")
    return t


def safety(spec: Spec, circuit: Circuit) -> list[dict[str, str]]:
    slots = {n.slot for n in circuit.nodes.values()}
    ids = {n.component_id for n in circuit.nodes.values()}
    out: list[dict[str, str]] = []
    add = lambda t, d: out.append({"title": t, "detail": d})      # noqa: E731
    if "holder" in slots:
        add("Sel 18650 bisa terbakar kalau korslet", "Pasang sel paling akhir. Jangan biarkan ujung kabel plus dan minus bersentuhan, dan jangan memakai sel yang penyok atau bungkusnya sobek.")
        add("B− dan OUT− bukan titik yang sama", "Minus baterai hanya ke B−. Minus beban hanya ke OUT−. Kalau keduanya disatukan, proteksi baterai tidak bekerja.")
        add("Jangan mengecas tanpa diawasi", "Hentikan kalau sel terasa terlalu panas untuk dipegang. Cas di permukaan yang tidak mudah terbakar.")
    cells = next((n for n in circuit.nodes.values() if n.slot == "holder"), None)
    if cells and cells.comp["spec"].get("cells", 1) > 1:
        add("Samakan tegangan sel sebelum dipasang paralel", "Ukur tiap sel. Selisihnya harus di bawah 0,05 V, dan semuanya sebaiknya sama merek, kapasitas, dan umurnya.")
    if "solar" in slots:
        add("Panel dan USB jangan dipakai bersamaan", "Keduanya masuk ke titik yang sama di papan charger. Cabut panel sebelum mengecas lewat USB.")
    if "charger-tp4056-c" in ids:
        add("Cas dengan kabel USB-A ke USB-C", "Banyak papan TP4056 tidak punya resistor CC, sehingga charger C-ke-C sering tidak mengeluarkan daya.")
    if any(n.set_v for n in circuit.nodes.values()):
        add("Setel modul tegangan sebelum menyambung beban", "Modul step-up baru bisa keluar di atas 20 V dan merusak beban dalam sekejap.")
    if "fan" in slots:
        add("Jauhkan jari dan rambut dari bilah", "Jangan menyalakan kipas saat tutup belakang terbuka di dekat anak-anak.")
    if "pump" in slots:
        add("Pompa harus terendam", "Pompa mini cepat rusak kalau berputar kering. Jaga papan elektronik tetap di atas permukaan air.")
    if "gas" in slots:
        add("Bukan alat keselamatan bersertifikat", "Sensor MQ perlu dipanaskan 24 jam sebelum hasilnya stabil dan bisa meleset. Untuk LPG tetap pasang detektor bersertifikat. LPG lebih berat dari udara, jadi letakkan alat dekat lantai.")
    if "relay" in slots:
        add("Hanya untuk beban tegangan rendah", "Rancangan ini tidak mencakup listrik 220 V. Pekerjaan listrik rumah perlu orang yang kompeten.")
    if spec.material == "PLA" and spec.fabrication == "3d_print":
        add("PLA melunak sekitar 60 °C", "Jangan ditinggal di mobil atau di bawah terik matahari. Pakai PETG untuk luar ruangan.")
    return out


def build(spec: Spec, plan: dict[str, Any], circuit: Circuit, P: dict[str, Any], parts: list[str], wires: list[dict[str, Any]], facts: dict[str, Any], firmware: dict[str, Any] | None) -> dict[str, Any]:
    laser = P["meta"]["method"] == "laser_cut"
    steps: list[dict[str, Any]] = []
    rec = {r["ref"]: r for r in P["components"]}
    inside = [r for r in rec if r in circuit.nodes]
    cover = "back" if laser else "cover"
    shell = [p for p in parts if p != cover]

    def step(phase: int, title: str, body: list[str], *, warn: list[str] | None = None, checks: list[dict] | None = None, image: dict | None = None, wire_ids: list[str] | None = None, nets: list[str] | None = None, minutes: int = 5, use: list[str] | None = None) -> None:
        steps.append({"id": f"s{len(steps) + 1}", "phase": PHASES[phase], "title": title, "body": body, "warn": warn or [], "checks": checks or [], "image": image, "wires": wire_ids or [], "nets": nets or [], "minutes": minutes, "use": use or []})

    # ---------------------------------------------------------------- persiapan
    todo = measure_list(circuit, None)
    if todo:
        step(0, "Ukur komponen yang datang" if laser else "Ukur komponen sebelum mencetak",
             ["Barang yang dijual sering berbeda 1 sampai 2 mm dari ukuran di gambar, jadi cocokkan dulu dengan barang aslinya.", "Kalau selisihnya lebih dari 0,5 mm, isi ukuran asli di halaman Komponen lalu buat ulang desainnya."],
             checks=[{"point": x["point"], "expect": x["expected"]} for x in todo], minutes=10)
    if laser:
        step(0, "Potong panel di mesin laser", [f"Kirim berkas panel-laser.dxf ke jasa potong. Bahannya akrilik {num(P['box']['t'])} mm, skala 1:1 dalam milimeter.",
             "Garis di lapisan POTONG dipotong tembus. Tulisan di lapisan GORES hanya digores tipis.", "Lebar potongan laser sudah dihitung, jadi jangan diberi kompensasi lagi.", "Lepas plastik pelindung setelah semua panel dicocokkan."],
             image={"show": parts, "focus": parts, "az": -34, "el": 24, "explode": 1.0}, minutes=20, use=[LABELS[p] for p in parts])
    else:
        est = facts["prints"]
        rows = [{"point": LABELS.get(k, k), "expect": f"{num(v['mass_g'], 0)} g, sekitar {num(max(v['hours'], 0.1))} jam"} for k, v in est.items()]
        step(0, "Cetak bagian casing", [f"Bahan {spec.material}, lapisan 0,2 mm, tiga dinding, isian 20 persen, tanpa penyangga.", "Berkas STL sudah menghadap arah cetak yang benar. Badan dicetak dengan muka depan menempel di meja.", "Bersihkan sisa benang di lubang sekrup dan lubang port."],
             checks=rows, image={"show": parts, "focus": parts, "az": -34, "el": 24, "explode": 1.0}, minutes=30, use=[LABELS.get(p, p) for p in parts])
    for n in circuit.nodes.values():
        if n.set_v:
            src = "adaptor 12 V" if n.elec["topology"] == "buck" else "adaptor USB 5 V"
            step(0, f"Setel {_low(n.label).removesuffix(f' {num(n.set_v)} V')} ke {num(n.set_v)} V", [
                f"Sambungkan sementara {n.comp['short']} ke {src}: plus ke {_pin(n, 'in+')}, minus ke {_pin(n, 'in-')}.", f"Ukur tegangan di {_pin(n, 'out+')} dan {_pin(n, 'out-')} dengan multimeter.",
                "Putar trimpot pelan-pelan. Pada modul baru, putarannya kadang baru terasa setelah 10 sampai 20 kali."], warn=["Jangan ada beban yang tersambung selama penyetelan."],
                checks=[{"point": f"{_pin(n, 'out+')} ke {_pin(n, 'out-')}", "expect": f"{num(n.set_v)} V, selisih paling besar 0,1 V"}], image={"show": [n.ref], "focus": [n.ref], "az": -30, "el": 30}, minutes=5, use=[n.comp["name"]])
    if firmware:
        step(0, "Unggah program ke mikrokontroler", [f"Buka program.ino di Arduino IDE, pilih papan {firmware['board']}.", ("Pasang pustaka: " + "; ".join(firmware["libraries"]) + ".") if firmware["libraries"] else "Tidak perlu pustaka tambahan.",
             "Unggah lewat USB sebelum papan dipasang ke casing, supaya mudah diulang." + (" Isi dulu nama dan kata sandi WiFi di bagian atas program." if firmware["wifi"] else "")], minutes=15,
             checks=[{"point": f"{p['device']}, {p['signal']}", "expect": p["pin"]} for p in firmware["pin_map"]], use=[next(n.comp["name"] for n in circuit.nodes.values() if n.slot == "mcu")])

    # ---------------------------------------------------------------- pasang komponen
    if laser:
        glue = [p for p in ("front", "left", "right", "top", "bottom", "divider") if p in parts]
        step(1, "Rangkai kotak akrilik", ["Pasang panel depan, kiri, kanan, atas, dan bawah tanpa lem dulu untuk memastikan jarinya pas." + (" Sekat masuk ke dua celah di panel samping." if "divider" in parts else ""),
             "Lem satu sudut demi satu sudut, tahan siku selama satu menit. Panel belakang jangan dilem."], image={"show": glue, "focus": glue, "az": 208, "el": 22}, minutes=20, use=[LABELS[p] for p in glue])
    for ref in inside:
        r, n = rec[ref], circuit.nodes[ref]
        m, face = n.comp["mount"], r["face"]
        img_front = {"show": [*shell, ref], "focus": [ref], "ghost": shell, "az": 205, "el": 20}
        img_side = {"show": [*parts, ref], "focus": [ref], "ghost": [], "az": 60 if face == "right" else -60 if face == "left" else 205 if face == "back" else -34, "el": 40 if face == "top" else -20 if face == "bottom" else 18}
        label = _low(n.label)
        if r["kind"] == "fan":
            nut = "M4 × 35" if n.comp["dims"]["d"] >= 20 else "M3 × 20"
            step(1, f"Pasang {label} di belakang gril depan", ["Cari dua panah di rangka kipas. Panah arah angin harus menghadap ke gril depan.", f"Masukkan empat baut {nut} dari depan, lalu kencangkan mur dari dalam secara menyilang.",
                 "Arahkan kabel kipas ke bawah" + (" dan lewatkan ke lubang di sekat." if P["duct"] else ".")], image=img_front, minutes=8, use=[n.comp["name"], f"4 baut {nut} dan mur"])
        elif r["kind"] == "snap":
            step(1, f"Tekan {label} ke panel {SIDE[face]}", ["Masukkan dari luar sampai kedua sayapnya mengunci.", "Kalau terlalu ketat, kikir sedikit tepi lubangnya."], image=img_side if face != "front" else {**img_side, "az": -30}, minutes=2, use=[n.comp["name"]])
        elif r["kind"] == "nut":
            step(1, f"Pasang {label} di panel {SIDE[face]}", [f"Lepas murnya, masukkan {'soket' if n.comp['class'] == 'dc_jack' else 'badannya'} dari luar, lalu kencangkan mur dari dalam."], image=img_side, minutes=3, use=[n.comp["name"]])
        elif r["kind"] == "flange":
            step(1, f"Pasang {label} di panel {SIDE[face]}", ["Masukkan badan servo dari luar, lalu kunci dengan " + ("dua baut M2 × 10 dan mur." if laser else "dua sekrup kecil bawaan servonya. Berhenti begitu kepalanya rata.")], image=img_side, minutes=5, use=[n.comp["name"], "2 baut M2 × 10 dan mur" if laser else "2 sekrup bawaan servo"])
        elif r["kind"] == "window":
            how = {"corners": "Selipkan papan di antara empat penahan, layar atau lubangnya menghadap ke luar.", "ring": "Tekan ke dalam cincin penahan sampai rata.", "posts": "Tempelkan ke empat tiang, lalu kencangkan sekrupnya."}[m["fix"]]
            if laser:
                how = "Tempelkan bezelnya ke balik panel, lalu kunci dengan empat baut M2,5 × 16 dan mur." if m["fix"] == "posts" else "Tempel dari dalam dengan double tape busa atau lem tembak di dua sisi."
            step(1, f"Pasang {label} di panel {SIDE[face]}", [how, "Beri sedikit lem tembak di dua sudut supaya tidak bergeser."] if not laser and m["fix"] != "posts" else [how], image=img_front if face == "front" else img_side, minutes=4, use=[n.comp["name"]] + (["4 baut M2,5 × 16 dan mur" if laser else "4 sekrup M2,5 × 8"] if m["fix"] == "posts" else []))
        elif r["kind"] == "light":
            step(1, f"Tempel {label} di tutup belakang", ["Potong strip di garis gunting menjadi lima bagian sama panjang, tempel berjajar menghadap ke depan.", "Sambung semua potongan paralel: plus ke plus, minus ke minus."], image={"show": [cover, ref], "focus": [ref], "ghost": [], "az": -28, "el": 18}, minutes=15, use=[n.comp["name"]])
        elif r["kind"] == "surface":
            step(1, f"Pasang {label} di sisi {SIDE[face]}", ["Solder kabel ke pad panel, lewatkan kabelnya ke lubang di tengah.", "Rekatkan panel dengan lem silikon di seluruh tepi supaya air tidak masuk."], image=img_side, minutes=10, use=[n.comp["name"]])
    glands = [r for r in P["components"] if r["cid"] == "gland-pg7"]
    if glands:
        step(1, "Pasang lubang kabel PG7", [f"Pasang {len(glands)} gland di panel samping, mur di dalam. Kencangkan kepalanya setelah kabel masuk."], image={"show": [*parts, *[g["ref"] for g in glands]], "focus": [g["ref"] for g in glands], "az": 50, "el": 18}, minutes=5, use=[registry.get("gland-pg7")["name"]])
    boards = [r for r in inside if rec[r]["face"] == "cover" and rec[r]["kind"] in ("board", "holder")]
    cells = max((circuit.nodes[r].comp["spec"].get("cells", 1) for r in boards if rec[r]["kind"] == "holder"), default=1)
    if cells > 1:
        step(1, "Pastikan holder baterai dirangkai paralel", ["Kalau tiap slot punya kaki sendiri, satukan semua kaki plus, lalu satukan semua kaki minus.", f"Pasang {cells} sel sebentar, ukur ujung kabelnya, lalu lepas lagi selnya."],
             checks=[{"point": "Kabel plus ke kabel minus holder", "expect": "3 sampai 4,2 V"}], warn=["Kalau terbaca 6 V atau lebih, holdernya dirangkai seri. Jangan disambung ke charger. Tukar dengan yang paralel."], minutes=5)
    if boards:
        where = []
        for ref in boards:
            r, n = rec[ref], circuit.nodes[ref]
            if r["kind"] == "holder":
                where.append(f"{n.label}: ikat dengan dua cable tie lewat celah di tutup. Kalau holdernya berkaki solder, sambung kabelnya dulu. Di bawahnya ada ruang {num(n.comp['mount'].get('lift', 0))} mm supaya kakinya tidak tertekan.")
            elif n.comp["mount"].get("port") and P.get("right") is not None:
                side = "kanan" if any(f.get("for") == ref for f in P["right"]) else "kiri"
                where.append(f"{n.label}: port USB menghadap sisi {side}.")
        fix = "Tempel tiap papan dengan double tape busa sesuai posisi di gambar." if laser else "Selipkan tiap papan di antara empat penahannya, lalu beri sedikit lem tembak di dua sudut."
        step(1, "Pasang papan di panel belakang" if laser else "Pasang papan di tutup belakang", [fix, *where], image={"show": [cover, *boards], "focus": boards, "ghost": [], "az": -30, "el": 20}, minutes=10, use=[circuit.nodes[b].comp["name"] for b in boards],
             warn=["Pastikan tidak ada kaki solder yang menyentuh logam atau papan lain."])

    # ---------------------------------------------------------------- kabel
    names = {"ground": ("Sambungkan jalur minus", "Mulai dari jalur minus supaya semua titik ukur punya acuan yang sama."), "power": ("Sambungkan jalur daya", "Kupas 4 mm, pilin, solder, lalu tutup dengan selongsong bakar."),
             "signal": ("Sambungkan kabel sinyal", "Kabel sinyal tipis. Beri sedikit kelonggaran supaya tutup bisa dibuka."), "audio": ("Sambungkan speaker", "Jaga kutub plus dan minus sama di kedua speaker supaya suara bas tidak hilang.")}
    kind_of = {n.id: n.kind for n in circuit.nets.values()}
    for kind, (title, intro) in names.items():
        ws = [w for w in wires if kind_of[w["net"]] == kind]
        if not ws:
            continue
        body, warn = [intro], []
        if kind == "ground" and "BATN" in kind_of:
            warn.append("Minus baterai hanya ke B−. Minus beban ke OUT−. Jangan disatukan.")
        if kind == "power":
            d = [n for n in circuit.nodes.values() if n.slot in ("diode", "flyback")]
            for x in d:
                far = "charger" if x.slot == "diode" else "jalur plus motor"
                body.append(f"{x.label}: garis di badan dioda menghadap ke {far}.")
            if any(n.slot == "fuse" for n in circuit.nodes.values()):
                body.append("Rumah sekring disambung di kabel plus holder, sedekat mungkin dengan holdernya. Pasang sekringnya paling akhir.")
            if "holder" in {n.slot for n in circuit.nodes.values()}:
                warn.append("Holder baterai harus kosong selama menyolder.")
        if any(n.slot == "divider" for n in circuit.nodes.values()) and kind == "signal":
            body.append("Resistor 1 kΩ dan 2 kΩ membentuk pembagi tegangan. Solder keduanya langsung di jalur ECHO atau AO, lalu bungkus.")
        step(2, title, body, warn=warn, wire_ids=[w["id"] for w in ws], nets=sorted({w["net"] for w in ws}), minutes=max(5, 3 * len(ws)), use=[f"{len(ws)} kabel"])

    # ---------------------------------------------------------------- uji
    main = next((n for n in circuit.nodes.values() if n.slot in ("charger", "power_jack", "usb_port")), None)
    checks = [{"point": "Buzzer multimeter antara jalur plus dan minus utama", "expect": "tidak berbunyi"}, {"point": "Buzzer di kedua kaki saklar saat posisi mati", "expect": "tidak berbunyi"}] if any(n.slot == "switch" for n in circuit.nodes.values()) else [{"point": "Buzzer multimeter antara 5 V dan GND", "expect": "tidak berbunyi"}]
    step(3, "Periksa korslet sebelum ada daya", ["Setel multimeter ke mode buzzer. Pastikan baterai dan adaptor belum terpasang."], checks=checks, minutes=5)
    volt = []
    for nid, point in (("BATP", "Baterai plus ke minus"), ("VBAT", "Keluaran charger OUT+ ke OUT−"), ("VSW", "Setelah saklar, posisi nyala"), ("V12", "Jalur 12 V"), ("V5", "Jalur 5 V"), ("V33", "Jalur 3,3 V")):
        net = circuit.nets.get(nid)
        if net and net.v:
            lo, hi = net.v
            volt.append({"point": point, "expect": f"{num(lo)} V" if abs(hi - lo) < 0.05 else f"{num(lo)} sampai {num(hi)} V"})
    slots = {n.slot for n in circuit.nodes.values()}
    if "holder" in slots:
        first = [*(["Masukkan sekring ke rumahnya."] if "fuse" in slots else []), "Pasang sel sesuai tanda plus dan minus di holder.", "Kalau keluaran charger 0 V, colok USB sebentar untuk membangunkan proteksinya."]
    elif "adaptor" in slots:
        first = ["Colok adaptor 12 V dengan saklar mati, ukur, baru nyalakan saklar."]
    else:
        first = ["Colok kabel USB dari adaptor minimal 5 V 2 A."]
    step(3, "Nyalakan pertama kali", [*first, "Ukur titik-titik berikut satu per satu. Kalau ada yang meleset, matikan dan periksa sambungannya."], checks=volt, warn=["Cabut daya segera kalau ada yang panas, berbau, atau berasap."], minutes=10,
         use=[f"{plan['choice']['cells']} sel 18650"] if "holder" in slots else [])

    # ---------------------------------------------------------------- tutup dan pakai
    closing = ["Rapikan kabel dengan cable tie, jauhkan dari bilah kipas." if "fan" in slots else "Rapikan kabel dengan cable tie."]
    if laser:
        closing.append("Selipkan mur M3 ke celah T di panel samping, lalu kencangkan empat baut M3 × 16 dari belakang. Jangan terlalu kencang, akrilik mudah retak.")
    else:
        closing.append("Pasang tutup dan kencangkan empat sekrup M3 × 10. Berhenti begitu kepala sekrup rata, plastiknya mudah dol.")
    if P["feet"]:
        closing.append("Pasang dua kaki dari bawah dengan empat baut M3 × 16, mur di dalam casing.")
    elif spec.pose == "standing":
        closing.append("Tempel empat karet kaki di bagian bawah.")
    if P["keyholes"]:
        gap = 2 * abs(P["keyholes"][0]["at"][0])
        closing.append(f"Untuk digantung, pasang {'dua sekrup berjarak ' + num(gap) + ' mm' if gap else 'satu sekrup'} di dinding, sisakan kepalanya 4 mm.")
    step(4, "Tutup casing", closing, image={"show": [*parts, *inside], "focus": [cover], "ghost": [], "az": 205, "el": 20, "explode": 0.45}, minutes=8, use=["4 baut M3 × 16 dan mur" if laser else "4 sekrup M3 × 10"])
    f = plan["validation"]["facts"]
    usage = []
    if f.get("runtime_h"):
        usage.append(f"Sekali cas menyala sekitar {num(f['runtime_h'], 1)} jam. Mengisi penuh lewat USB sekitar {num(f['usb_charge_h'], 1)} jam.")
    if f.get("solar_hours_day"):
        usage.append(f"Di bawah matahari cerah, panel menambah sekitar {num(f['solar_hours_day'], 1)} jam pemakaian per hari. Hadapkan panel tegak lurus ke matahari.")
    if firmware and firmware["wifi"]:
        usage.append("Alamat halaman pemantau muncul di Serial Monitor saat alat tersambung ke WiFi.")
    if "fan" in slots:
        usage.append("Bersihkan debu di gril belakang sebulan sekali.")
    if "holder" in slots:
        usage.append("Simpan dengan baterai sekitar setengah penuh kalau tidak dipakai lebih dari sebulan.")
    step(4, "Pakai dan rawat", usage or ["Colok daya, alat langsung menyala."], image={"show": [*parts, *inside], "focus": [], "ghost": [], "az": -34, "el": 20}, minutes=0)
    return {"steps": steps, "tools": tools(P, circuit), "safety": safety(spec, circuit), "measure": todo, "minutes": sum(s["minutes"] for s in steps), "phases": [p for p in PHASES if any(s["phase"] == p for s in steps)]}


def _pin(n, kind: str) -> str:
    return next(p["name"] for p in n.comp["pins"] if p["kind"] == kind)
