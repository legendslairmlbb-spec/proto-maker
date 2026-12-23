"""Label kebenaran untuk snapshot Tokopedia 22 Des 2026, ditulis manual dengan membaca judulnya.

A:<id>  judul ini memang komponen <id> dan boleh dipakai otomatis
V:<id>  listing multi-varian; harus minta pilih varian, tidak boleh dipakai langsung
X       bukan barang yang dicari, atau berisiko; tidak boleh diterima otomatis
"""

F12, F5 = "fan-120x25-12v", "fan-120x25-5v"
LABELS = {
    "kipas dc 12v 120mm": [f"A:{F12}"] * 6 + ["X", "X", "X", f"V:{F12}", f"A:{F12}", f"A:{F12}", "X", f"A:{F12}", f"A:{F12}", f"V:{F12}", f"V:{F12}", f"V:{F12}", f"A:{F12}", "V:fan-92x25-12v", "V:fan-80x25-12v", "X"],
    "kipas usb 5v 120mm": ["X", f"A:{F5}", f"A:{F5}", f"A:{F5}", f"A:{F5}", f"A:{F5}", "X", f"V:{F5}", "X"],
    "panel surya mini 6v 1w": ["A:solar-6v-1w", "A:solar-6v-1w", "X", "V:solar-6v-1w", "X", "V:solar-6v-1w", "A:solar-6v-1w", "A:solar-6v-1w"],
    "solar panel 6v 3w": ["A:solar-6v-3w", "A:solar-6v-3w", "V:solar-6v-3w", "A:solar-6v-3w", "A:solar-6v-3w", "X", "X"],
    "panel surya 6wp 6v": ["V:solar-6v-6w", "X", "A:solar-6v-6w", "X", "X"],
    "tp4056 type c proteksi": ["V:charger-tp4056-c", "A:charger-tp4056-c", "V:charger-tp4056-c", "A:charger-tp4056-c", "A:charger-tp4056-c", "A:charger-tp4056-c", "V:charger-tp4056-c", "X", "V:charger-tp4056-c"],
    "mt3608 step up 2a": ["A:boost-mt3608"] * 6 + ["X"],
    "holder baterai 18650 2 slot paralel": ["V:holder-18650-2p", "X", "A:holder-18650-2p", "V:holder-18650-2p", "X", "V:holder-18650-2p", "X", "V:holder-18650-2p", "V:holder-18650-2p"],
    "baterai 18650 2600mah original": ["A:cell-18650-2600", "A:cell-18650-2600", "X", "A:cell-18650-2600", "X", "A:cell-18650-2600", "A:cell-18650-2600", "A:cell-18650-2600", "A:cell-18650-2600"],
    "saklar rocker kcd1 2 pin": ["A:switch-kcd1", "A:switch-kcd1", "V:switch-kcd1", "X", "A:switch-kcd1", "A:switch-kcd1", "X"],
    "jack dc female panel 5.5x2.1": ["X", "X", "A:jack-dc-022k", "X", "A:jack-dc-022k", "A:jack-dc-022b"],      # yang pertama dilihat fotonya 23 Des 2026: ulir besar, DC-022K
    "dioda 1n5819": ["A:diode-1n5819"] * 5,
    "kabel silikon awg 22": ["A:wire-awg22", "V:wire-awg22", "A:wire-awg22", "A:wire-awg22", "A:wire-awg22"],
    "baut m4 x 35 mur": ["A:bolt-m4x35"] * 6,
    "baut m3x10 jp mur": ["V:screw-m3x10", "X", "X", "A:screw-m3x10"],
    "filament petg 1.75mm 1kg": ["A:filament-petg"] * 4,
    "esp32 devkit v1 30 pin": ["A:mcu-esp32-devkit"] * 6,
    "esp32 c3 super mini": ["A:mcu-esp32c3-mini"] * 4,
    "sensor kelembaban tanah kapasitif v1.2": ["A:sensor-soil-cap"] * 3,
    "pompa air mini 5v celup": ["A:pump-mini-5v"] * 3,
    "modul mosfet trigger 15a 400w pwm": ["A:mosfet-d4184"] * 4,
    "oled 0.96 i2c ssd1306": ["A:display-oled-096"] * 5,
    "ct14 bluetooth amplifier 5w type c": ["X", "A:amp-bt-ct14"],
    "speaker 40mm 4 ohm 3w": ["A:speaker-40mm"] * 3,
    "led strip 5v usb putih 2835": ["A:led-strip-5v-50"] * 3,
    "sensor pir hc-sr501": ["A:sensor-pir-sr501"] * 3,
    "sensor dht22 am2302": ["A:sensor-dht22"] * 3,
}

# Kumpulan kedua: tidak dipakai saat menyusun aturan, jadi menjadi uji jujur (holdout).
HOLDOUT = {
    "toko cncstorebandung": [
        "X", "V:charger-tp4056-c", "X", "A:boost-mt3608", "A:boost-mt3608", "X", "V:holder-18650-2p", "X", "X", "A:switch-kcd1", "X", "X",
        "X", "A:jack-dc-022k", "X", "A:fan-80x25-12v", "X", "X", "X", "A:wire-awg22", "A:wire-awg22", "X", "X", "X", "X", "V:charger-cn3791-6v", "X", "V:bolt-m3x20",
    ],
    "dioda 1n5822 3a": ["A:diode-1n5822"] * 5 + ["X"],
    "modul usb type c female breakout 5v": ["A:usb-c-breakout", "X", "A:usb-c-breakout"],
    "cable gland pg7": ["V:gland-pg7", "A:gland-pg7", "V:gland-pg7", "V:gland-pg7"],
}
