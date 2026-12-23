"""Program awal Arduino dari peta pin yang sudah divalidasi.

Tujuannya alat langsung hidup dan semua sambungan bisa diuji, bukan produk jadi.
Ambang batas ditaruh di bagian atas supaya mudah disesuaikan.
"""

from __future__ import annotations

from typing import Any

from ..circuit.graph import Circuit
from ..spec.schema import Spec

BOARD = {"mcu-esp32-devkit": ("ESP32 Dev Module", "esp32"), "mcu-esp32c3-mini": ("ESP32C3 Dev Module (USB CDC On Boot: Enabled)", "esp32"), "mcu-nano": ("Arduino Nano", "avr")}
LIBS = {"temp_humidity": "DHT sensor library (Adafruit)", "temp_probe": "OneWire dan DallasTemperature", "light_level": "BH1750 (Christopher Laws)", "oled": "Adafruit SSD1306 dan Adafruit GFX",
        "lcd": "LiquidCrystal I2C (Frank de Brabander)", "servo_esp": "ESP32Servo", "servo_avr": "Servo"}


def _pin(name: str) -> str:
    return name[4:] if name.startswith("GPIO") else name[1:] if name.startswith("D") and name[1:].isdigit() else name


def sketch(spec: Spec, circuit: Circuit) -> dict[str, Any] | None:
    mcu = next((n for n in circuit.nodes.values() if n.slot == "mcu"), None)
    if mcu is None:
        return None
    board, family = BOARD.get(mcu.component_id, ("Papan Arduino", "avr"))
    esp = family == "esp32"
    adc_max, vref = (4095, 3.3) if esp else (1023, 5.0)
    pins: dict[tuple[str, str], str] = {}
    for net in circuit.nets.values():                          # peta (slot, sinyal) -> pin, dibaca dari graph
        here = [p for r, p in net.pins if r == mcu.ref]
        for ref, p in net.pins:
            if ref != mcu.ref and here:
                pins.setdefault((circuit.nodes[ref].slot, p), here[0])
    for ref, node in circuit.nodes.items():                    # sinyal lewat pembagi tegangan: telusuri dua net
        if node.slot == "divider" and node.component_id == "res-1k":
            a, b = circuit.net_of(ref, "1"), circuit.net_of(ref, "2")
            if a and b:
                src = next(((circuit.nodes[r].slot, p) for r, p in a.pins if r != ref), None)
                dst = next((p for r, p in b.pins if r == mcu.ref), None)
                if src and dst:
                    pins[src] = dst
    drive: dict[str, str] = {}
    for m in circuit.nodes.values():
        if m.slot == "driver":
            out = next(n for n in circuit.nets.values() if (m.ref, "OUT+") in n.pins)
            load = next(circuit.nodes[r].slot for r, _ in out.pins if circuit.nodes[r].slot in ("fan", "light", "pump"))
            trig = circuit.net_of(m.ref, "TRIG/PWM")
            drive[load] = next(p for r, p in trig.pins if r == mcu.ref)

    has = spec.has
    inc, defs, glob, setup, read, act, show, libs = [], [], [], [], [], [], [], []
    P = lambda slot, sig: _pin(pins[(slot, sig)])          # noqa: E731
    fields: list[tuple[str, str, str]] = []                 # nama variabel, label, satuan

    if has("temp_humidity"):
        libs.append(LIBS["temp_humidity"]); inc.append("#include <DHT.h>")
        defs.append(f"const int PIN_DHT = {P('temp_humidity', 'DATA')};"); glob += ["DHT dht(PIN_DHT, DHT22);", "float suhu = NAN, lembap = NAN;"]
        setup.append("dht.begin();"); read += ["suhu = dht.readTemperature();", "lembap = dht.readHumidity();"]
        fields += [("suhu", "Suhu", "C"), ("lembap", "Lembap", "%")]
    if has("temp_probe"):
        libs.append(LIBS["temp_probe"]); inc += ["#include <OneWire.h>", "#include <DallasTemperature.h>"]
        defs.append(f"const int PIN_PROBE = {P('temp_probe', 'DATA (kuning)')};"); glob += ["OneWire kabelProbe(PIN_PROBE);", "DallasTemperature probe(&kabelProbe);", "float suhuCairan = NAN;"]
        setup.append("probe.begin();"); read += ["probe.requestTemperatures();", "suhuCairan = probe.getTempCByIndex(0);"]
        fields.append(("suhuCairan", "Cairan", "C"))
    if has("distance"):
        defs += [f"const int PIN_TRIG = {P('distance', 'TRIG')};", f"const int PIN_ECHO = {P('distance', 'ECHO')};"]; glob.append("float jarak = NAN;")
        setup += ["pinMode(PIN_TRIG, OUTPUT);", "pinMode(PIN_ECHO, INPUT);"]
        read += ["digitalWrite(PIN_TRIG, LOW); delayMicroseconds(3);", "digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10); digitalWrite(PIN_TRIG, LOW);",
                 "unsigned long gema = pulseIn(PIN_ECHO, HIGH, 30000UL);", "jarak = gema ? gema * 0.0343f / 2 : NAN;"]
        fields.append(("jarak", "Jarak", "cm"))
    if has("soil_moisture"):
        defs += [f"const int PIN_TANAH = {P('soil_moisture', 'AOUT')};", f"const int TANAH_KERING = {round(adc_max * 2.6 / vref) if esp else 560};   // hasil baca di udara, kalibrasi ulang", f"const int TANAH_BASAH = {round(adc_max * 1.2 / vref) if esp else 270};    // hasil baca tercelup air"]
        glob.append("float tanah = NAN;"); read.append("tanah = constrain(map(analogRead(PIN_TANAH), TANAH_KERING, TANAH_BASAH, 0, 100), 0, 100);")
        fields.append(("tanah", "Tanah", "%"))
    if has("gas"):
        defs.append(f"const int PIN_UDARA = {P('gas', 'AO')};"); glob.append("float udara = NAN;"); read.append(f"udara = analogRead(PIN_UDARA) * 100.0f / {adc_max};")
        fields.append(("udara", "Udara", "%"))
    if has("light_level"):
        libs.append(LIBS["light_level"]); inc.append("#include <BH1750.h>"); glob += ["BH1750 luxmeter;", "float cahaya = NAN;"]
        setup.append("luxmeter.begin();"); read.append("cahaya = luxmeter.readLightLevel();"); fields.append(("cahaya", "Cahaya", "lx"))
    if has("motion"):
        defs.append(f"const int PIN_GERAK = {P('motion', 'OUT')};"); glob.append("bool gerak = false;"); setup.append("pinMode(PIN_GERAK, INPUT);"); read.append("gerak = digitalRead(PIN_GERAK);")
    if has("button"):
        defs.append(f"const int PIN_TOMBOL = {P('button', '1')};"); glob.append("bool aktif = true;"); setup.append("pinMode(PIN_TOMBOL, INPUT_PULLUP);")

    outs = {"fan": ("KIPAS", "kipas"), "light": ("LAMPU", "lampu"), "pump": ("POMPA", "pompa")}
    for slot, (const, var) in outs.items():
        if slot in drive:
            defs.append(f"const int PIN_{const} = {_pin(drive[slot])};"); glob.append(f"bool {var} = false;"); setup += [f"pinMode(PIN_{const}, OUTPUT);", f"digitalWrite(PIN_{const}, LOW);"]
            act.append(f"digitalWrite(PIN_{const}, {var} ? HIGH : LOW);")
    if has("alarm"):
        defs.append(f"const int PIN_BUZZER = {P('alarm', '+')};"); glob.append("bool bunyi = false;"); setup.append("pinMode(PIN_BUZZER, OUTPUT);"); act.append("digitalWrite(PIN_BUZZER, bunyi ? HIGH : LOW);")
    if has("relay"):
        defs.append(f"const int PIN_RELAY = {P('relay', 'IN')};"); glob.append("bool relay = false;"); setup.append("pinMode(PIN_RELAY, OUTPUT);"); act.append("digitalWrite(PIN_RELAY, relay ? HIGH : LOW);   // sebagian modul aktif LOW, balik bila perlu")
    if has("servo"):
        libs.append(LIBS["servo_esp" if esp else "servo_avr"]); inc.append("#include <ESP32Servo.h>" if esp else "#include <Servo.h>")
        defs += [f"const int PIN_SERVO = {P('servo', 'PWM (oranye)')};", "const int SUDUT_TUTUP = 0;", "const int SUDUT_BUKA = 90;"]; glob += ["Servo servo;", "bool buka = false;"]
        setup += ["servo.attach(PIN_SERVO);", "servo.write(SUDUT_TUTUP);"]; act.append("servo.write(buka ? SUDUT_BUKA : SUDUT_TUTUP);")

    # ---- aturan bawaan: pasangan sensor dan aktuator yang wajar ----
    rules: list[str] = []
    on = "aktif && " if has("button") else ""
    if "pump" in drive and has("soil_moisture"):
        defs += ["const float SIRAM_DI_BAWAH = 35;      // persen", "const unsigned long LAMA_SIRAM = 3000;", "const unsigned long JEDA_SIRAM = 600000UL;   // beri waktu air meresap"]
        glob.append("unsigned long siramTerakhir = 0;")
        rules += [f"if ({on}!pompa && tanah < SIRAM_DI_BAWAH && (siramTerakhir == 0 || millis() - siramTerakhir > JEDA_SIRAM)) {{ pompa = true; siramTerakhir = millis(); }}", "if (pompa && millis() - siramTerakhir > LAMA_SIRAM) pompa = false;"]
    elif "pump" in drive:
        rules.append(f"pompa = {on or ''}true;".replace("&& true", "").replace("aktif  ", "aktif"))
    if "fan" in drive:
        if has("temp_humidity"):
            defs += ["const float KIPAS_NYALA = 30, KIPAS_MATI = 28;   // derajat C"]
            rules += [f"if ({on}suhu >= KIPAS_NYALA) kipas = true;", f"if (suhu <= KIPAS_MATI{' || !aktif' if on else ''}) kipas = false;"]
        elif has("gas"):
            defs.append("const float UDARA_BURUK = 45;"); rules.append(f"kipas = {on}udara > UDARA_BURUK;")
        else:
            rules.append("kipas = aktif;" if on else "kipas = true;")
    if "light" in drive:
        if has("motion"):
            glob.append("unsigned long gerakTerakhir = 0;"); defs.append("const unsigned long LAMPU_TAHAN = 30000UL;")
            rules += ["if (gerak) gerakTerakhir = millis();", f"lampu = {on}gerakTerakhir && millis() - gerakTerakhir < LAMPU_TAHAN;"]
        elif has("light_level"):
            defs.append("const float GELAP_DI_BAWAH = 40;   // lux"); rules.append(f"lampu = {on}cahaya < GELAP_DI_BAWAH;")
        else:
            rules.append("lampu = aktif;" if on else "lampu = true;")
    if has("servo"):
        if has("distance"):
            defs += ["const float BUKA_DI_BAWAH = 20;    // cm", "const unsigned long TAHAN_BUKA = 3000;"]; glob.append("unsigned long bukaTerakhir = 0;")
            rules += [f"if ({on}jarak > 0 && jarak < BUKA_DI_BAWAH) {{ buka = true; bukaTerakhir = millis(); }}", "if (buka && millis() - bukaTerakhir > TAHAN_BUKA) buka = false;"]
        elif on:
            rules.append("buka = aktif;")
    if has("alarm"):
        cond = "gerak" if has("motion") else "udara > 45" if has("gas") else "suhu > 38" if has("temp_humidity") else "jarak > 0 && jarak < 15" if has("distance") else "tanah < 20" if has("soil_moisture") else "suhuCairan > 60" if has("temp_probe") else "aktif" if on else "false"
        rules.append(f"bunyi = {on if cond != 'aktif' else ''}{cond};")
    if has("relay"):
        cond = "suhu > 30" if has("temp_humidity") else "gerak" if has("motion") else "tanah < 35" if has("soil_moisture") else "jarak > 0 && jarak < 20" if has("distance") else "aktif" if on else "true"
        rules.append(f"relay = {cond};")

    lines = [f'tulis("{label}: ", {var}, "{unit}");' for var, label, unit in fields]
    if has("motion"):
        lines.append('tulisStatus("Gerak: ", gerak);')
    disp = next((n for n in circuit.nodes.values() if n.slot == "display"), None)
    if disp or has("light_level"):
        inc.insert(0, "#include <Wire.h>")
        if esp:
            net = {k: next((p for r, p in circuit.nets[k].pins if r == mcu.ref), None) for k in ("SDA", "SCL") if k in circuit.nets}
            if len(net) == 2:
                setup.insert(0, f"Wire.begin({_pin(net['SDA'])}, {_pin(net['SCL'])});")
        else:
            setup.insert(0, "Wire.begin();")
    if disp:
        if disp.component_id == "display-lcd1602":
            libs.append(LIBS["lcd"]); inc.append("#include <LiquidCrystal_I2C.h>"); glob += ["LiquidCrystal_I2C layar(0x27, 16, 2);   // bila kosong, coba alamat 0x3F", "int baris = 0;"]
            setup += ["layar.init();", "layar.backlight();"]
            show += ["void mulaiLayar() { layar.clear(); baris = 0; }", "void selesaiLayar() {}", "void keLayar(const String &s) { if (baris < 2) { layar.setCursor(0, baris++); layar.print(s.substring(0, 16)); } }"]
        else:
            libs.append(LIBS["oled"]); inc += ["#include <Adafruit_GFX.h>", "#include <Adafruit_SSD1306.h>"]; glob.append("Adafruit_SSD1306 layar(128, 64, &Wire, -1);")
            setup.append("layar.begin(SSD1306_SWITCHCAPVCC, 0x3C);")
            show += ["void mulaiLayar() { layar.clearDisplay(); layar.setTextColor(SSD1306_WHITE); layar.setTextSize(1); layar.setCursor(0, 0); }", "void selesaiLayar() { layar.display(); }",
                     "void keLayar(const String &s) { layar.println(s); layar.println(); }"]
    else:
        show += ["void mulaiLayar() {}", "void selesaiLayar() {}", "void keLayar(const String &) {}"]

    wifi = spec.wifi and esp
    if wifi:
        inc += ["#include <WiFi.h>", "#include <WebServer.h>"]
        defs = ['const char *WIFI_NAMA = "ISI_NAMA_WIFI";', 'const char *WIFI_SANDI = "ISI_KATA_SANDI";'] + defs
        glob += ["WebServer server(80);", "String ringkasan;"]
        setup += ["WiFi.begin(WIFI_NAMA, WIFI_SANDI);", "for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);", 'Serial.println(WiFi.status() == WL_CONNECTED ? "Buka http://" + WiFi.localIP().toString() : String("WiFi belum tersambung"));',
                  'server.on("/", []() { server.send(200, "text/html; charset=utf-8", "<meta name=viewport content=\'width=device-width\'><meta http-equiv=refresh content=3><pre style=\'font:18px sans-serif\'>" + ringkasan + "</pre>"); });', "server.begin();"]

    I = lambda rows, n=2: "\n".join(" " * n + r for r in rows)          # noqa: E731
    code = f"""// {spec.name}
// Dibuat otomatis oleh Proto Maker dari rangkaian yang sudah divalidasi.
// Papan   : {board}
// Pustaka : {'; '.join(dict.fromkeys(libs)) or 'tidak ada tambahan'}

{chr(10).join(dict.fromkeys(inc)) or '#include <Arduino.h>'}

// ---- Pin dan ambang batas ----
{chr(10).join(defs)}

// ---- Keadaan alat ----
{chr(10).join(glob)}

{chr(10).join(show)}

void catat(const String &s) {{
  Serial.println(s);
  keLayar(s);
{'  ringkasan += s + "<br>";' if wifi else ''}
}}

void tulis(const char *label, float nilai, const char *satuan) {{
  catat(isnan(nilai) ? String(label) + "tidak terbaca" : String(label) + String(nilai, 1) + " " + satuan);
}}

void tulisStatus(const char *label, bool ya) {{
  catat(String(label) + (ya ? "ya" : "tidak"));
}}

void setup() {{
  Serial.begin(115200);
{I(setup)}
}}

void bacaSensor() {{
{I(read) or '  // tidak ada sensor'}
}}

void aturKeluaran() {{
{I(rules + act) or '  // tidak ada keluaran'}
}}

void loop() {{
  static unsigned long bacaTerakhir = 0;
{I(['static bool tadi = HIGH;', 'bool kini = digitalRead(PIN_TOMBOL);', 'if (tadi == HIGH && kini == LOW) { aktif = !aktif; delay(30); }', 'tadi = kini;']) if has('button') else ''}
{'  server.handleClient();' if wifi else ''}
  if (bacaTerakhir == 0 || millis() - bacaTerakhir > 2000) {{
    bacaTerakhir = millis();
    bacaSensor();
{'    ringkasan = "";' if wifi else ''}
    mulaiLayar();
{I(lines, 4)}
    selesaiLayar();
  }}
  aturKeluaran();
}}
"""
    import re
    code = re.sub(r"\n\s*\n\s*\n+", "\n\n", code)
    code = re.sub(r"\{\n\n", "{\n", code)
    return {"board": board, "libraries": list(dict.fromkeys(libs)), "code": code, "filename": "program.ino", "pin_map": circuit.pin_map, "wifi": wifi}
