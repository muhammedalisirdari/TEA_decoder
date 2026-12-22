# Görev: DXI Hex Değer Çözücü (ETC / Sıcaklık / AD7949) – küçük masaüstü uygulaması

Test operatörleri FPGA kartından DXI üzerinden 32 bit hex değerler okuyor. Bu değerleri elle hesaplamak zorunda kalmasınlar diye küçük bir pop-up masaüstü uygulaması istiyorum. Operatör okuduğu hex değeri ilgili alana yazacak, uygulama değeri anında çözüp anlamlı birimlerle (saniye, °C, V) ve durum bilgisiyle gösterecek.

Uygulama karta bağlanmayacak, yalnızca elle girilen değerleri yorumlayacak.

## Teknik tercihler

- **Python 3.10+ ve Tkinter (ttk).** Yalnızca standart kütüphane kullan, harici paket olmasın.
- Windows'ta çalışacak. `PyInstaller --onefile --windowed` ile tek bir `.exe` üretilebilmeli. Build komutunu README'ye yaz.
- Kod yapısı:
  - `decoders.py`: UI'dan bağımsız, saf hesaplama fonksiyonları. Her fonksiyon bir sonuç nesnesi döndürsün (değerler, durum: OK / UYARI / HATA, mesaj listesi).
  - `app.py`: Tkinter arayüzü.
  - `tests/test_decoders.py`: Aşağıdaki bütün örnek değerler için pytest testleri.
- Bütün DXI adresleri ve sabitler (1855, 6.55, 2.5 V, 16384, 0.25 s vb.) dosyanın başında isimli sabitler olarak dursun.
- Arayüz dili Türkçe.

## Genel arayüz

- Küçük pencere, yaklaşık 650×550. Boyutu değiştirilebilsin.
- 3 sekme (ttk.Notebook): **ETC**, **Sıcaklık (TMP100)**, **AD7949**.
- Her sekmenin en üstünde gri bir **"Formüller"** kutusu olsun. Kutuda o sekmedeki hesapların formülleri ve kısa bir açıklama yer alsın (içerikler aşağıda).
- Sağ alt köşede **"Her şeyi sıfırla"** butonu olsun. Bütün sekmelerdeki giriş ve sonuç alanlarını temizlesin. Kalibrasyon gibi ayar alanlarını da varsayılan değerlerine döndürsün.
- Sol altta **"Her zaman üstte"** onay kutusu olsun (`wm_attributes('-topmost')`). Operatör DXI aracını kullanırken pencere önde kalsın diye.
- Hesap, kullanıcı yazarken **anında** yapılsın. Ayrı bir "Hesapla" butonu olmasın.
- Durum renkleri: yeşil = OK, turuncu = UYARI, kırmızı = HATA. Sonuçlar okunaklı ve büyük punto olsun.
- Sonuç alanları seçilip kopyalanabilsin (salt okunur Entry ya da Text). Operatör sonucu Excel test raporuna yapıştıracak.

## Hex giriş kuralları (tüm alanlar)

- Şu biçimlerin hepsi kabul edilsin: `0x4C360100`, `4C360100`, `4c360100`, `4C 36 01 00`, `4C_36_01_00`, `08`, `0x8`.
- Boşluk ve `_` karakterleri silinsin, `0x` öneki atılsın, büyük/küçük harf fark etmesin.
- En fazla 8 hex hane olsun. 8'den kısa girişler soldan sıfırla tamamlansın: `1D` → `0x0000001D`.
- Geçersiz bir karakter ya da 8'den fazla hane girilirse, alanın altında kırmızı bir hata mesajı göster, hesap yapma, uygulama çökmesin.
- Normalize edilmiş değeri her zaman `0x%08X` formatında göster.

---

## Sekme 1: ETC (DS1683 elapsed time counter)

**Girişler:**

- ETC değeri (DXI 0x60)
- ETC status (DXI 0x61)

**Formüller kutusu:**

```
DXI'daki 4 bayt ters sıradadır: [31:24] = DS1683 0Ah (en düşük bayt) … [7:0] = 0Dh (en yüksek bayt)
ETC sayacı = bayt_ters(okunan)
Süre [s]   = ETC sayacı × 0,25
Doğruluk   : ±%5 (DS1683 RC zaman tabanı, tEI = 237,5…262,5 ms)
Status 0x08 = son I2C okuması başarılı
```

**Hesap:**

1. `etc = bswap32(raw)`. Bayt sırası ters çevrilmiş değeri hex ve ondalık olarak göster.
2. `seconds = etc * 0.25`
3. Süreyi `X gün Y sa Z dk W sn` formatında göster. Ayrıca toplam saati (2 ondalık) ve toplam saniyeyi göster.
4. Tolerans aralığını göster: `seconds × 0.95 … seconds × 1.05`. Bu aralığı da sa/dk/sn formatında yaz.
5. `etc == 0xFFFFFFFF` ise UYARI ver: "Sayaç doyuma ulaştı (≈34 yıl), artık saymıyor".

**Status (0x61):**

- `[7:0] == 0x08` ve `[31:8] == 0` → OK: "I2C okuması başarılı, değer güncel".
- `0x00` → UYARI: "Henüz başarılı okuma yok (reset sonrası)".
- Diğer değerler → HATA: "I2C hatası, ETC değeri güncel değil (son geçerli değer)".
- `[31:8] != 0` → UYARI: "Üst bitler 0 olmalı".
- Status girilmemişse durum alanı boş kalsın. Hesap yine de yapılsın.

**Test değerleri:**

| Giriş | Bayt ters çevrilmiş | Sonuç |
|---|---|---|
| `0x4C360100` | `0x0001364C` = 79436 | 19859 s = 5 sa 30 dk 59 sn |
| `0x10000000` | `0x00000010` = 16 | 4 s |
| `0x40380000` | `0x00003840` = 14400 | 3600 s = 1 sa |
| `0x00000000` | 0 | 0 s |

---

## Sekme 2: Sıcaklık (2× TMP100)

İki sensör yan yana ya da alt alta iki grup halinde gösterilsin: **TMP1** (I2C adresi 0x48) ve **TMP2** (I2C adresi 0x4A).

**Girişler:**

- TMP1 değeri (DXI 0x62), TMP1 status (DXI 0x63)
- TMP2 değeri (DXI 0x64), TMP2 status (DXI 0x65)

**Formüller kutusu:**

```
[7:0] = sıcaklık, işaretli 8 bit (ikiye tümleyen), doğrudan °C
°C = int8(okunan & 0xFF)        ([31:8] her zaman 0 olmalı)
Çözünürlük 1 °C. FPGA kesirli kısmı atar, yani gerçek sıcaklık T … T+0,94 °C arasındadır.
Sensör doğruluğu: tipik ±0,5 °C, en fazla ±2 °C (−25…85 °C)
Ölçülen: PCB / çip sıcaklığı (ortam havası değil)
Status 0x08 = son I2C okuması başarılı
```

**Hesap (her sensör için):**

1. `t = raw & 0xFF`, `t >= 128` ise `t -= 256`.
2. Büyük punto olarak `t °C` göster.
3. Altına gerçek aralığı yaz: `t … t+0,94 °C`. Sensör hatasıyla birlikte olası aralığı da yaz: `t−2 … t+2,94 °C`.
4. `[31:8] != 0` → UYARI: "Üst bitler 0 olmalı, yanlış adres okunmuş olabilir".
5. `t > 125` ya da `t < -55` → UYARI: "Sensör çalışma aralığı dışında".
6. Status kuralları ETC sekmesindekiyle aynı.

**İki sensör de girilmişse:**

- `|TMP1 − TMP2|` farkını göster.
- Fark 5 °C'den büyükse bilgi notu ekle: "Sensörler arasında belirgin fark var, sensörlerin yerleşimini kontrol edin".

**Test değerleri:**

| Giriş | Sonuç |
|---|---|
| `0x1D` | 29 °C |
| `0x19` | 25 °C |
| `0x50` | 80 °C |
| `0x00` | 0 °C |
| `0xFF` | −1 °C |
| `0xF6` | −10 °C |
| `0xC9` | −55 °C |
| `0x7F` | 127 °C (UYARI) |
| `0x0000011D` | 29 °C (UYARI: üst bitler) |

---

## Sekme 3: AD7949 (14 bit ADC)

Bu sekme 4 alt gruba bölünsün. Gerekirse içerik kaydırılabilir (scroll) olsun.

### 3a. Bağlantı testi (DXI 0x50)

- `0x89ABCDEF` girilirse → OK: "DXI bağlantısı ve adres çözümü çalışıyor".
- Başka bir değer girilirse → HATA: "DXI bağlantısında sorun var".

### 3b. STATUS (DXI 0x08)

**Bit çözümü** (her biti ayrı bir satırda göster):

| Bit | Ad | Anlamı |
|---|---|---|
| [0] | busy | 1 = tarama çalışıyor |
| [1] | err | 1 = hata var, kanal değerlerine güvenme |
| [7:4] | err_code | ilk oluşan hatanın kodu |
| [8] | init_done | 1 = power-up tamamlandı |

**Bilinen değerler** (anlamı ve "Ne yapmalı" bilgisini göster):

| Değer | Anlamı | Ne yapmalı | Durum |
|---|---|---|---|
| `0x00000000` | Hiç başlatılmamış | START gönderin | UYARI |
| `0x00000101` | Çalışıyor, hata yok | Normal | OK |
| `0x00000100` | Durdu, hata yok | Normal (stop sonrası) | OK |
| `0x00000012` | Hata 1: maske boş | START verisini kontrol edin | HATA |
| `0x00000022` / `0x00000023` | Hata 2: readback (ADC'nin geri okuduğu ayar beklenenle tutmuyor) | SDO hattını kontrol edin ya da RB_EXPECT = "CURRENT" deneyin | HATA |
| `0x00000082` | Hata 8: timeout, SPI tarafı takıldı | STOP, sonra START | HATA |
| `0x00000092` / `0x000000A2` / `0x000000B2` | Hata 9 / A / B: iç yapı hatası | STOP, sonra START; tekrarlıyorsa raporlayın | HATA |

**Notlar:**

- err_code = 2 ve `0x...22` değeri, art arda ERR_LIMIT (4) kez hatalı tarama olduğunu ve driver'ın durduğunu gösterir. Bunu not olarak yaz.
- Listede olmayan bir değer gelirse bitleri yine çöz. "Tanımsız kombinasyon" diye UYARI ver.
- Sabit bilgi notu: "STATUS okuması hatayı temizlemez, yeni START temizler. Yapısal hatalardan (8, 9, A, B) sonra init_done = 0 olur."

### 3c. Kanallar IN0–IN3 (DXI 0x10–0x13)

4 satır olsun. Her satırda şunlar bulunsun:

- Hex giriş alanı
- İsteğe bağlı **"Beklenen gerilim [V]"** alanı
- Sonuçlar

**Formüller kutusu:**

```
[31] = 1 → kanal en az bir kez ölçüldü (geçerli)   |   [30:14] her zaman 0
Kod      = okunan & 0x3FFF          (0 … 16383, straight binary)
Gerilim  = Kod × 2,5 / 16384 V      (1 kod = 152,6 µV)
Ölçme aralığı 0 … 2,5 V. Kod 16383 (0x3FFF) = tam skala ya da overrange.
Beklenen kod = round(V × 16384 / 2,5)
```

**Hesap:**

1. `valid = raw >> 31`, `code = raw & 0x3FFF`, `V = code × 2.5 / 16384`.
2. Kodu (ondalık ve hex) ve gerilimi (V, 4 ondalık; ayrıca mV) göster.
3. Durum kuralları:
   - `raw == 0` → UYARI: "Kanal henüz ölçülmedi".
   - `valid == 0` (ve raw ≠ 0) → HATA: "Geçerli değil, değeri kullanmayın".
   - `[30:14] != 0` → UYARI: "Beklenmeyen bitler set".
   - `code == 0x3FFF` → UYARI: "Tam skala / overrange (≥ 2,49985 V). Giriş 2,6 V'u geçmemeli".
4. Beklenen gerilim girilmişse:
   - Beklenen kodu ve farkı LSB cinsinden göster (mV karşılığıyla birlikte).
   - |fark| ≤ 10 LSB → OK.
   - 10 < |fark| ≤ 100 LSB → UYARI: "%1 bölücü direnç toleransı ≈ ±80 kod olabilir".
   - |fark| > 100 LSB → HATA.
   - Bu eşikler dosyanın başında sabit olarak dursun.

**Test değerleri:**

| Giriş | Kod | Gerilim | Not |
|---|---|---|---|
| `0x80000000` | 0 | 0 V | |
| `0x80000003` | 3 | ≈ 0,46 mV | |
| `0x80002000` | 8192 | 1,25 V | |
| `0x80003333` | 13107 | ≈ 2,0 V | |
| `0x80003EB8` | 16056 | ≈ 2,45 V | |
| `0x80003FFF` | 16383 | | UYARI: overrange |
| `0x00000000` | | | UYARI: ölçülmedi |
| `0x00002000` | | | HATA: geçersiz |

Beklenen gerilim testleri: 1,25 V → beklenen kod 8192. Okunan 8276 → fark +84 LSB → UYARI.

### 3d. Sıcaklık (DXI 0x18) ve tarama sayacı (DXI 0x09)

**Sıcaklık girişleri:**

- Hex değer
- **"Kalibrasyon kodu (25 °C'deki kod)"** alanı, varsayılan 1855

**Formüller kutusu:**

```
[31] = 1 geçerli, [13:0] = ham sıcaklık kodu (AD7949 die sıcaklığı)
°C ≈ 25 + (Kod − Kal_kod) / 6,55        (Kal_kod varsayılan 1855; eğim 1 mV/°C = 6,55 kod/°C)
Yalnız tipik değerler (datasheet min/max vermez). Mutlak °C için bilinen bir sıcaklıkta
okunan kodu kalibrasyon kodu olarak girin (tek nokta offset kalibrasyonu).
Ölçülen çipin iç sıcaklığıdır, ortamdan biraz yüksek olabilir.
```

**Sıcaklık hesabı:**

- °C'yi 1 ondalıkla göster.
- Kodu ve Vtemp değerini göster: `kod × 2,5 / 16384` (mV).
- `raw == 0` → UYARI: "Henüz ölçülmedi (sıcaklık kapalı ya da START'tan sonra 5 ms geçmedi)".
- `valid == 0` → HATA.

**Sıcaklık test değerleri:**

| Giriş | Sonuç |
|---|---|
| `0x800006FE` | ≈ 15,1 °C |
| `0x8000073F` | 25,0 °C |
| `0x80000780` | ≈ 34,9 °C |
| `0x80000845` | ≈ 65,0 °C |
| `0x00000000` | UYARI: ölçülmedi |

**Tarama sayacı (0x09):**

- Girişler: İlk okuma (hex), İkinci okuma (hex), Aradaki süre [s] (varsayılan 1).
- Fark = `(ikinci − ilk) mod 2^32`. Taşma durumunu da doğru hesapla.
- Hızı göster: `fark / süre` tarama/s.
- Beklenen değer yaklaşık 1000 tarama/s (1000 µs periyot):
  - 800–1200 arası → OK.
  - Fark 0 → HATA: "Sayaç artmıyor, ADC taranmıyor".
  - Diğer değerler → UYARI.
- Bilgi notu: "Kanallardan önce ve sonra okunan iki değer eşitse, dört kanal aynı taramaya aittir."

### 3e. Referans komutlar (salt okunur bilgi kutusu)

Hesap yok, operatöre hatırlatma amaçlı bir kutu:

```
0x01 ← 0x00020F01 : START, IN0–IN3, sıcaklık kapalı, sürekli mod
0x01 ← 0x00030F01 : START, IN0–IN3 + sıcaklık, sürekli mod (önce STOP, busy = 0 bekle)
0x00 ← 0x00000001 : STOP
```

---

## Kabul kriterleri

1. `pytest` çalıştırıldığında yukarıdaki bütün test değerleri geçmeli.
2. Geçersiz girişlerde (`xyz`, `123456789`, boş alan) uygulama çökmemeli ve alan altında anlaşılır bir mesaj göstermeli.
3. "Her şeyi sıfırla" butonu 3 sekmedeki bütün alanları temizlemeli ve kalibrasyon kodunu 1855'e, süre alanını 1'e döndürmeli.
4. Bütün sonuçlar seçilip kopyalanabilmeli.
5. README'de şunlar yer almalı: çalıştırma komutu (`python app.py`), test komutu, PyInstaller ile exe üretme komutu ve hangi DXI adresinin hangi alana girileceğini gösteren kısa bir tablo.

Kodu yazmadan önce bana kısa bir plan sun. Belirsiz gördüğün bir nokta varsa sor.
