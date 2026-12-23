# Proto Maker

Tulis ide produk fisik, dapat paket siap bangun: komponen yang benar-benar dijual di toko lokal, rangkaian yang sudah diperiksa, casing 3D, gambar teknik, daftar belanja, dan panduan rakit. Semuanya berjalan di komputer Anda.

Cocok untuk alat elektronika DC sederhana dalam satu kotak: kipas, lampu, sensor, alarm, penyiram tanaman, speaker, dan sejenisnya.

## Menjalankan

**Windows.** Klik dua kali `mulai.bat`. Pertama kali butuh internet beberapa menit untuk memasang pustaka. Setelah itu situsnya terbuka di http://localhost:8787.

**Linux atau macOS.** Jalankan `./mulai.sh`.

Yang dibutuhkan hanya Python 3.12 atau 3.13, atau [uv](https://docs.astral.sh/uv/) yang mengunduh Python sendiri. Node tidak dibutuhkan karena situsnya sudah dibangun.

Proyek Anda disimpan di folder `proyek/`. Folder itu tidak ikut ke Git, jadi unduhan dari GitHub dimulai tanpa proyek.

## Alur kerja

1. **Spesifikasi.** Tulis idenya. Paling banyak tiga pertanyaan muncul, hanya untuk hal yang mengubah hasil.
2. **Komponen.** Semua kombinasi komponen dihitung, divalidasi, lalu dipilih yang paling cocok dengan harga toko, stok, target lama menyala, dan anggaran. Rangkaiannya langsung terlihat.
3. **Persetujuan pertama.** Setelah komponen dan biaya disetujui, barulah casing dibuat.
4. **Desain 3D.** Casing dihitung dari ukuran komponen, lalu diperiksa: tabrakan, dudukan, tebal dinding, jari ke bilah kipas, akses port, sekrup, aliran udara, dan kestabilan. Yang gagal diperbaiki sendiri, paling banyak delapan putaran.
5. **Gambar teknik dan persetujuan kedua.** Lembar berdimensi dalam PDF, DXF, dan SVG.
6. **Belanja.** Dikelompokkan per toko supaya ongkir sedikit, lengkap dengan toko cadangan.
7. **Rakit.** Langkah bergambar, daftar potong kabel, titik ukur multimeter, dan program Arduino kalau alatnya memakai mikrokontroler.

Kalau satu komponen habis, tekan **Cari pengganti**. Komponennya diganti, rangkaian diperiksa ulang, dan casing menyesuaikan ukuran tanpa mengubah kode desainnya. Setiap perubahan menjadi versi baru, dan versi lama bisa dibuka lagi.

## Harga dan stok dari toko

Setiap barang dicari di **Shopee** dulu, lalu **Tokopedia**. Toko lain (Lazada, Blibli, AliExpress) baru dibuka kalau barangnya tidak ketemu di dua toko itu. Toko lain bisa dimatikan satu per satu di **Pengaturan**.

Data awalnya 202 listing Tokopedia yang dibaca pada 22 Desember 2026. Untuk memperbaruinya, pilih satu dari dua pembaca berikut. Keduanya boleh dipakai bersamaan.

### Lewat Apify

1. Salin key dari [Apify Console](https://console.apify.com/settings/integrations), lalu tempel di **Pengaturan**, bagian Apify.
2. Isi satu key atau lebih, dipisah koma: `key1,key2,key3`. Jumlahnya tidak dibatasi.
3. Tekan **Periksa semua key** untuk melihat sisa kreditnya. Pemeriksaan ini tidak memakai kredit.

Key dipakai berurutan. Kalau satu key kehabisan kredit, ditolak, atau sedang penuh, pencarian pindah sendiri ke key berikutnya dan melanjutkan barang yang sama. Kalau semua key habis, antreannya menunggu dan tidak ada yang hilang.

Biayanya sekitar $0,025 per barang yang dicari dan $0,015 per halaman barang Shopee yang dibuka. Satu putaran untuk proyek kipas sekitar $0,50. Perkiraannya selalu tampil sebelum tombol ditekan, dan hasil di bawah 24 jam dipakai lagi.

> **Ketentuan Apify** hanya membolehkan [satu akun pribadi per orang](https://docs.apify.com/legal/general-terms-and-conditions). Untuk key cadangan, pakai akun organisasi atau paket berbayar.

### Lewat Chrome Anda sendiri

1. Buka `chrome://extensions` di Chrome, nyalakan **Mode pengembang**.
2. Pilih **Muat yang belum dikemas**, lalu pilih folder `extension`.
3. Halaman **Toko** akan menandai pembaca toko sebagai aktif.

Ekstensi itu membuka halaman Shopee dan Tokopedia di Chrome Anda satu per satu dengan jeda, membaca isinya, lalu mengirimnya ke komputer ini. Toko lain hanya bisa dibaca lewat Apify.

- **Tokopedia** bisa dibaca tanpa login.
- **Shopee** hanya menampilkan hasil pencarian setelah Anda login di Chrome. Kalau Shopee meminta login atau verifikasi, antreannya berhenti, tabnya dibiarkan terbuka, dan Anda yang menyelesaikannya. Tekan **Lanjutkan** setelah itu.
- Ekstensi tidak mengisi login, tidak melewati captcha, dan tidak menyamar.

Ketentuan toko membatasi pengambilan data otomatis, jadi pakai seperlunya untuk belanja sendiri. Kalau nanti dibuka untuk umum, pakai API resmi atau program afiliasinya. Kode afiliasi bisa diisi di halaman **Pengaturan**.

## Apakah barang di toko sama dengan gambar?

Tekan **Cari dan cocokkan barang** di tahap Komponen atau Belanja. Untuk setiap barang yang menentukan ukuran casing, aplikasi melakukan ini:

1. **Ukuran.** Angka di judul, varian, dan deskripsi dibandingkan dengan ukuran di gambar teknik.
2. **Bentuk.** Kata penjual dibaca dulu, misalnya MT3608 yang punya port USB atau ESP32 38 pin. Setelah itu fotonya dibandingkan dengan gambar komponen oleh model yang bisa melihat gambar.
3. **Ganti.** Barang yang terbukti beda disingkirkan, lalu pilihan berikutnya diperiksa.

Hasilnya salah satu dari tiga: **Sama dengan gambar**, **Belum pasti sama** beserta alasannya, atau **Beda dari gambar**. Tekan **Bandingkan** untuk melihat gambar komponen dan foto penjual berdampingan. Di sana Anda bisa memutuskan sendiri, atau menekan **Samakan gambar dengan barang ini** supaya casingnya mengikuti ukuran barang itu.

Pemeriksaan foto butuh model yang bisa melihat gambar. Atur di **Pengaturan**, bagian Pemeriksa foto produk, lalu tekan **Uji dengan satu gambar**. Tanpa model itu, ukurannya tetap dicocokkan dan fotonya Anda bandingkan sendiri.

Penjual sering tidak menulis ukuran, dan foto tidak bisa memastikan sampai persepuluhan milimeter. **Sebelum mencetak casing, ukur barangnya dengan jangka sorong** lalu isi hasilnya. Tahap Gambar teknik menunjukkan barang mana yang perlu diukur.

## LLM (opsional)

Semua fitur utama jalan tanpa LLM. Kalau dihubungkan, LLM dipakai untuk membaca ide yang rumit, menilai listing yang meragukan, mengubah bentuk casing lewat kalimat, mengkritik render dari beberapa sudut, dan memeriksa foto produk. Angka, rangkaian, dan ukuran tetap dihitung kode biasa.

Atur di **Pengaturan**: server yang kompatibel dengan OpenAI (Ollama, OpenRouter, Gemini, LM Studio, 9router) atau Claude API. Model pemeriksa foto boleh berbeda dari LLM utama. Semuanya bisa juga diatur lewat berkas `.env`, contohnya di `.env.example`. Kunci API dan key Apify disimpan di `proyek/pengaturan.json` di komputer ini dan tidak pernah ditampilkan lagi secara utuh.

## Ukuran komponen

`registry/components/*.json` adalah satu-satunya sumber ukuran untuk gambar. Ukuran dari judul, deskripsi, atau foto pelapak hanya dipakai untuk membandingkan. Angkanya baru masuk ke gambar kalau Anda sendiri yang menekan **Samakan gambar dengan barang ini**, dan sejak itu ditandai **Mengikuti ukuran penjual**.

Kalau ukuran komponen berubah setelah gambar dibuat, proyeknya memberi tahu dan menawarkan **Buat ulang desain**.

Setiap ukuran punya sumber. Yang bertanda **Umum untuk modul klon** atau **Belum terverifikasi** sebaiknya diukur dulu dengan jangka sorong. Isi hasilnya di halaman **Komponen**, lalu buat ulang desainnya. Hasil ukur disimpan terpisah di `proyek/registry-ukuran-saya.json`, jadi tidak hilang saat registry diperbarui.

Komponen baru yang mirip komponen lama bisa ditambah dari halaman yang sama. Jenis yang benar-benar baru ditambahkan di berkas JSON, lalu jalankan `python -m protomaker.tools gambar`.

## Isi folder proyek

Setiap versi punya folder sendiri, misalnya `proyek/kipas-.../v1`:

| Berkas | Isi |
| --- | --- |
| `cetak/` atau `potong/` | STL siap cetak, atau DXF siap potong laser |
| `3d/` | STEP rakitan dan tiap bagian |
| `gambar-teknik/` | PDF, DXF, dan SVG berdimensi |
| `desain.py`, `parameter.json` | Kode bentuk dan angka ukurannya, terpisah |
| `rangkaian.json`, `diagram-kabel.svg`, `kabel.csv` | Rangkaian, diagram, daftar potong kabel |
| `belanja.csv`, `belanja.json` | Daftar belanja dengan harga saat itu |
| `panduan-rakit.pdf` | Panduan rakit bergambar |
| `program/program.ino` | Program Arduino, hanya kalau ada mikrokontroler |
| `verifikasi.json`, `substitusi.json` | Hasil pemeriksaan dan riwayat penggantian komponen |

## Yang sudah diuji

- **Kipas**, dari ide sampai panduan rakit, lewat situsnya di Chrome sungguhan.
- **84 ide lain**, dari alarm gas sampai pompa akuarium. Semua rangkaiannya lolos validator dan semua casing cetak 3D lolos pemeriksaan geometri. Versi akrilik diuji pada 46 gabungan fungsi yang berbeda dan lolos semua.
- **Pencocokan judul toko.** Pada 41 judul yang belum pernah dilihat, 38 dinilai benar di percobaan pertama.
- **Tujuh barang proyek kipas** dicocokkan dengan halaman aslinya di Tokopedia pada 23 Desember 2026, ukuran dan fotonya. Dari situ tiga hal di gambar dikoreksi: panjang step-up MT3608 menjadi 37 mm, soket DC menjadi tipe DC-022K yang ulirnya 11,6 mm, dan holder baterai diberi ruang 4 mm untuk kaki solder.
- **Pembacaan ide tanpa LLM.** Pada 77 ide yang belum pernah dilihat, 59 terbaca tepat di percobaan pertama. Sisanya perlu dikoreksi di halaman Spesifikasi. Aturannya sudah diperbaiki setelah itu.

## Batasannya

- **Belum pernah dirakit sungguhan.** Geometri dan rangkaian lolos pemeriksaan perangkat lunak. Rakit satu prototipe dan ukur sebelum membuat banyak.
- **Pembaca Apify baru diuji dengan server tiruan** yang meniru masukan dan keluaran di dokumentasinya, karena menjalankan yang asli butuh key. Mulai dengan satu proyek kecil sebelum memperbarui semuanya.
- **Pembaca Shopee lewat Chrome baru diuji pada halaman tiruan**, karena halaman aslinya butuh login. Tokopedia sudah diuji pada situs aslinya.
- **Pemeriksa foto otomatis baru diuji dengan model tiruan.** Ketelitiannya tergantung model yang Anda pakai, jadi hasilnya tetap bisa Anda batalkan.
- **Program Arduino lolos pemeriksaan kompilasi, belum dijalankan di papan.**
- **LLM baru diuji dengan server tiruan.** Mutu hasilnya tergantung model yang Anda pakai.
- Bentuk casing baru dua: kotak cetak 3D dan kotak akrilik. Engsel, roda gigi, dan mekanisme lain belum ada. Untuk servo, yang dirancang hanya dudukannya.
- Tegangan yang ditangani hanya DC sampai 12 V. Listrik 220 V tidak didukung, termasuk di sisi beban relay.
- Alarm gas dan asap bukan alat keselamatan bersertifikat.

## Untuk pengembang

```
protomaker/     server: spec, market, plan, circuit, cad, output, api
registry/       komponen kanonik, gambar, STEP, dan data toko awal
extension/      ekstensi Chrome pembaca toko
web/            situs (React, Vite); hasil bangunnya di web/dist
tests/          uji otomatis
proyek/         data Anda, tidak ikut git
```

**Uji.** `pip install -r requirements-uji.txt`, lalu `python -m pytest`. Uji situs dan ekstensi butuh Google Chrome dan port 8787 kosong. Kalau Chrome tidak ada, uji itu dilewati.

**Mengubah situs.** `cd web`, `npm install`, `npm run dev` untuk pengembangan, `npm run build` untuk hasil akhir. Saat pengembangan, tambahkan `?data=buruk`, `kosong`, `satu`, atau `banyak` di alamatnya untuk melihat tampilan dengan data terburuk.

**Variabel.** `PROTOMAKER_PORT`, `PROTOMAKER_DATA`, `APIFY_KEYS`, `LLM_*`, dan `VISION_*` di `.env.example`. Ekstensi hanya mengenal port 8787.

**Scraper dan toko.** `registry/toko.json` berisi urutan toko, nama scraper Apify, masukannya, dan perkiraan biayanya. Scraper bisa diganti di sana tanpa mengubah kode.

**Tampilan tanpa internet.** `PROTOMAKER_DATA=/tmp/coba PROTOMAKER_PORT=8799 python tests/situs_tiruan.py` menjalankan situs lengkap dengan Apify, toko, foto, dan model tiruan.

**Perkakas.** `python -m protomaker.tools` menampilkan perintah untuk membuat STEP dan gambar komponen, serta mencocokkan ulang semua listing.

### Sumber ukuran utama

- TP4056 USB-C: [datasheet AZ-Delivery](https://cdn.shopify.com/s/files/1/1509/1638/files/TP4056-TypeC_datasheet.pdf), dan [catatan TinyTronics soal resistor CC](https://www.tinytronics.nl/en/power/bms-and-chargers/li-ion-and-li-po/with-protection-circuit/tp4056-usb-c-li-ion-charger-1a-with-li-ion-protection-circuit)
- TP4056 micro USB: [Envistia Mall](https://support.envistiamall.com/?p=317), [NKON](https://nkon.nl/en/robotdyn-tp4056-micro-usb-lader-1a.html)
- Saklar KCD1: [Würth WS-RSTV](https://www.we-online.com/catalog/datasheet/471016264142.pdf)
- Soket DC-022B: [Tempero Systems](https://temperosystems.com.au/?p=16801)
- Soket DC-022K dan step-up MT3608: halaman produk di Tokopedia, dibaca 23 Desember 2026
- Holder 2×18650: [NKON](https://nkon.nl/en/2x-18650-batterijhouder-met-klemmen-en-losse-draden.html)
- CN3791: [Lee's Electronic](https://leeselectronic.com/en/product/1586-mini-mppt-solar-charger-cn3791-6v-input-42v-out.html)
- ESP32 DevKit V1: [forum Fritzing](https://forum.fritzing.org/t/doit-esp32-devkit-v1/6158/9)
- LCD 16×2: [Vishay 016M002B](https://wwwpub.zih.tu-dresden.de/~ss17/wiki/www.mr.inf.tu-dresden.de/wiki/016m002bf528.pdf?fileId=327)
