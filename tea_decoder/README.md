# DXI Hex Değer Çözücü

FPGA kartından DXI ile okunan 32 bit hex değerleri saniye, °C ve V olarak gösteren masaüstü uygulaması.
Karta bağlanmaz, yalnızca elle girilen değerleri yorumlar.

## Hazır .exe dosyasını indirme (Windows)

[DXI_Cozucu.exe dosyasını indirin](https://github.com/muhammedalisirdari/TEA_decoder/releases/latest/download/DXI_Cozucu.exe)
ve çift tıklayın. Kurulum ya da Python gerekmez. Dosya imzasız olduğu için Windows ilk açılışta uyarı gösterebilir.

Tarayıcı `.exe` indirmesini "tehlikeli dosya" diye engellerse
[DXI_Cozucu.zip dosyasını indirin](https://github.com/muhammedalisirdari/TEA_decoder/releases/latest/download/DXI_Cozucu.zip),
sağ tıklayıp **Tümünü ayıkla** deyin ve çıkan `DXI_Cozucu.exe`'ye çift tıklayın.

`main` dalında kod her değiştiğinde GitHub Actions testleri çalıştırır, yeni `.exe` üretir ve yayınlar.

## Python ile çalıştırma

Python 3.10 ya da üstü yeterlidir, ek paket gerekmez. Komutları bu klasörde (`tea_decoder/`) çalıştırın.

```bash
python app.py
```

## Test

```bash
python -m pip install pytest
```

```bash
python -m pytest
```

## .exe dosyasını elle üretme (Windows)

```bash
python -m pip install pyinstaller
```

```bash
python -m PyInstaller --onefile --windowed --name DXI_Cozucu app.py
```

Sonuç: `dist\DXI_Cozucu.exe`. PyInstaller yalnızca çalıştığı işletim sistemi için dosya üretir,
bu yüzden `.exe` için komutu Windows'ta çalıştırın.

## Hangi adres hangi alana girilir?

| DXI adresi | Sekme | Alan |
|---|---|---|
| `0x60` | ETC | ETC değeri |
| `0x61` | ETC | ETC status |
| `0x62` | Sıcaklık (TMP100) | TMP1 değeri |
| `0x63` | Sıcaklık (TMP100) | TMP1 status |
| `0x64` | Sıcaklık (TMP100) | TMP2 değeri |
| `0x65` | Sıcaklık (TMP100) | TMP2 status |
| `0x50` | AD7949 | Bağlantı testi: Test değeri |
| `0x08` | AD7949 | STATUS |
| `0x10` – `0x13` | AD7949 | Kanallar IN0 – IN3 |
| `0x18` | AD7949 | Sıcaklık |
| `0x09` | AD7949 | Tarama sayacı: İlk okuma ve İkinci okuma |

## Giriş biçimi

- `0x4C360100`, `4C360100`, `4c 36 01 00` ve `4C_36_01_00` aynı değerdir. Kısa girişler soldan sıfırla tamamlanır.
- Ondalık alanlarda hem `1,25` hem `1.25` yazılabilir. Sonuçlar virgüllü gösterilir.
- Kalibrasyon kodu ondalıktır. Hex yazmak için `0x` öneki kullanın (`0x73F` = 1855).

## STATUS (0x08) yorumu

Hatalar `err` ve `err_code` bitlerinden tanınır, `init_done` ve `busy` bitleri sonucu değiştirmez.
Örneğin `0x00000022` ve `0x00000122` aynı readback hatası olarak gösterilir.

## Dosyalar

- `decoders.py`: adresler, sabitler, eşikler ve bütün hesaplar
- `app.py`: Tkinter arayüzü
- `tests/test_decoders.py`: hesap testleri
- `tests/test_app.py`: arayüz testleri (ekran yoksa atlanır)
