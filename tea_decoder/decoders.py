"""DXI hex değerlerini çözen saf hesaplama fonksiyonları (arayüzden bağımsız)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from enum import IntEnum
from typing import Any, NamedTuple

# --------------------------------------------------------------------------
# DXI adresleri
# --------------------------------------------------------------------------
ADDR_ETC_VALUE = 0x60
ADDR_ETC_STATUS = 0x61
ADDR_TMP1_VALUE = 0x62
ADDR_TMP1_STATUS = 0x63
ADDR_TMP2_VALUE = 0x64
ADDR_TMP2_STATUS = 0x65
ADDR_ADC_CTRL_STOP = 0x00
ADDR_ADC_CTRL_START = 0x01
ADDR_ADC_STATUS = 0x08
ADDR_ADC_SCAN_COUNT = 0x09
ADDR_ADC_CHANNELS = (0x10, 0x11, 0x12, 0x13)
ADDR_ADC_TEMPERATURE = 0x18
ADDR_LINK_TEST = 0x50

# --------------------------------------------------------------------------
# Sabitler
# --------------------------------------------------------------------------
HEX_MAX_DIGITS = 8

# I2C status (ETC ve TMP100 için ortak)
I2C_STATUS_NONE = 0x00
I2C_STATUS_OK = 0x08

# DS1683
ETC_TICK_S = 0.25
ETC_TOLERANCE = 0.05
ETC_SATURATED = 0xFFFFFFFF

# TMP100
TMP1_I2C_ADDR = 0x48
TMP2_I2C_ADDR = 0x4A
TMP_TRUNCATION_C = 0.94  # FPGA'nın attığı kesirli kısım
TMP_MAX_ERROR_C = 2
TMP_MIN_C = -55
TMP_MAX_C = 125
TMP_DIFF_LIMIT_C = 5

# AD7949
LINK_TEST_VALUE = 0x89ABCDEF
ADC_VREF_V = 2.5
ADC_FULL_SCALE = 16384
ADC_CODE_MASK = 0x3FFF
ADC_LSB_MV = ADC_VREF_V * 1000 / ADC_FULL_SCALE
ADC_DIFF_OK_LSB = 10
ADC_DIFF_WARN_LSB = 100
ADC_TEMP_REF_C = 25
ADC_TEMP_CAL_CODE = 1855
ADC_TEMP_CODES_PER_C = 6.55
ADC_ERR_LIMIT = 4

SCAN_DEFAULT_PERIOD_S = 1
SCAN_RATE_MIN = 800
SCAN_RATE_MAX = 1200
SCAN_RATE_NOMINAL = 1000


# --------------------------------------------------------------------------
# Sonuç tipleri
# --------------------------------------------------------------------------
class Status(IntEnum):
    """Durum; büyük değer daha ağırdır."""

    INFO = 0
    OK = 1
    WARN = 2
    ERROR = 3

    @property
    def label(self) -> str:
        return {0: "", 1: "OK", 2: "UYARI", 3: "HATA"}[self.value]


class Message(NamedTuple):
    status: Status
    text: str


@dataclass(frozen=True)
class Result:
    values: dict[str, Any] = field(default_factory=dict)
    status: Status = Status.OK
    messages: list[Message] = field(default_factory=list)


def _result(values: dict[str, Any], messages: list[Message]) -> Result:
    """Mesajlardaki en ağır durumu sonucun durumu yapar."""
    status = max((m.status for m in messages), default=Status.OK)
    return Result(values, max(status, Status.OK), messages)


class InputError(ValueError):
    """Kullanıcıya gösterilecek giriş hatası."""


# --------------------------------------------------------------------------
# Giriş ayrıştırma ve biçimlendirme
# --------------------------------------------------------------------------
def parse_hex(text: str) -> int | None:
    """Hex girişi sayıya çevirir. Boş giriş None, hatalı giriş InputError."""
    digits = re.sub(r"[\s_]", "", text)
    if not digits:
        return None
    if digits[:2] in ("0x", "0X"):
        digits = digits[2:]
        if not digits:
            raise InputError("0x'ten sonra hex hane girin")
    bad = re.search(r"[^0-9a-fA-F]", digits)
    if bad:
        raise InputError(f"Geçersiz karakter: '{bad.group()}' (0-9, A-F)")
    if len(digits) > HEX_MAX_DIGITS:
        raise InputError(f"En fazla {HEX_MAX_DIGITS} hane ({len(digits)} girildi)")
    return int(digits, 16)


def parse_decimal(text: str) -> float | None:
    """Virgüllü ya da noktalı ondalık sayı. Boş giriş None."""
    text = text.strip()
    if not text:
        return None
    if not re.fullmatch(r"[+-]?([0-9]+([.,][0-9]*)?|[.,][0-9]+)", text):
        raise InputError("Geçersiz sayı (örnek: 1,25)")
    return float(text.replace(",", "."))


def parse_expected_voltage(text: str) -> float | None:
    volts = parse_decimal(text)
    if volts is not None and not 0 <= volts <= ADC_VREF_V:
        raise InputError(f"0 … {fmt(ADC_VREF_V)} V arasında olmalı")
    return volts


def parse_period(text: str) -> float | None:
    seconds = parse_decimal(text)
    if seconds is not None and seconds <= 0:
        raise InputError("Süre 0'dan büyük olmalı")
    return seconds


def parse_cal_code(text: str) -> int | None:
    """Kalibrasyon kodu: ondalık ya da 0x önekli hex."""
    text = text.strip()
    if not text:
        return None
    if text[:2] in ("0x", "0X"):
        code = parse_hex(text)
    elif re.fullmatch(r"[0-9]+", text):
        code = int(text) if len(text) <= 10 else ADC_FULL_SCALE
    else:
        raise InputError("Ondalık tam sayı girin (hex için 0x)")
    if code > ADC_CODE_MASK:
        raise InputError(f"0 … {ADC_CODE_MASK} arasında olmalı")
    return code


def format_hex(value: int) -> str:
    return f"0x{value:08X}"


def fmt(value: float, decimals: int | None = None, sign: bool = False) -> str:
    """Virgüllü ondalık. decimals verilmezse en çok 2 hane, sondaki sıfırlar atılır."""
    text = f"{value:.{2 if decimals is None else decimals}f}"
    if decimals is None:
        text = text.rstrip("0").rstrip(".")
    if float(text) == 0:
        text = text.lstrip("-")
    if sign and float(text) > 0:
        text = "+" + text
    return text.replace(".", ",")


def format_duration(seconds: float) -> str:
    """'X gün Y sa Z dk W sn'; sıfır olan birimler yazılmaz."""
    centis = round(seconds * 100)
    minutes, centis = divmod(centis, 60 * 100)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    parts = [f"{n} {unit}" for n, unit in ((days, "gün"), (hours, "sa"), (minutes, "dk")) if n]
    if centis or not parts:
        parts.append(f"{fmt(centis / 100)} sn")
    return " ".join(parts)


# --------------------------------------------------------------------------
# I2C status (ETC 0x61, TMP100 0x63 / 0x65)
# --------------------------------------------------------------------------
def decode_i2c_status(raw: int, name: str = "ETC") -> Result:
    code, upper = raw & 0xFF, raw >> 8
    if code == I2C_STATUS_OK:
        messages = [Message(Status.OK, "I2C okuması başarılı, değer güncel")]
    elif code == I2C_STATUS_NONE:
        messages = [Message(Status.WARN, "Henüz başarılı okuma yok (reset sonrası)")]
    else:
        messages = [
            Message(Status.ERROR, f"I2C hatası, {name} değeri güncel değil (son geçerli değer)")
        ]
    if upper:
        messages.append(Message(Status.WARN, "Üst bitler 0 olmalı"))
    return _result({"code": code}, messages)


def apply_i2c_status(value: Result, i2c: Result | None) -> Result:
    """Status değerden daha ağırsa değerin durumunu da ona yükseltir."""
    if i2c is None or i2c.status <= value.status:
        return value
    note = Message(i2c.status, f"Status {i2c.status.label}: önce I2C durumuna bakın")
    return replace(value, status=i2c.status, messages=[*value.messages, note])


# --------------------------------------------------------------------------
# ETC (DS1683)
# --------------------------------------------------------------------------
def bswap32(raw: int) -> int:
    return int.from_bytes(raw.to_bytes(4, "big"), "little")


def decode_etc(raw: int) -> Result:
    etc = bswap32(raw)
    seconds = etc * ETC_TICK_S
    messages = []
    if etc == ETC_SATURATED:
        messages.append(Message(Status.WARN, "Sayaç doyuma ulaştı (≈34 yıl), artık saymıyor"))
    return _result(
        {
            "etc": etc,
            "seconds": seconds,
            "hours": seconds / 3600,
            "min_seconds": seconds * (1 - ETC_TOLERANCE),
            "max_seconds": seconds * (1 + ETC_TOLERANCE),
        },
        messages,
    )


# --------------------------------------------------------------------------
# TMP100
# --------------------------------------------------------------------------
def decode_tmp100(raw: int) -> Result:
    t = raw & 0xFF
    if t >= 128:
        t -= 256
    messages = []
    if raw >> 8:
        messages.append(
            Message(Status.WARN, "Üst bitler 0 olmalı, yanlış adres okunmuş olabilir")
        )
    if not TMP_MIN_C <= t <= TMP_MAX_C:
        messages.append(Message(Status.WARN, "Sensör çalışma aralığı dışında"))
    return _result(
        {
            "temp": t,
            "true_range": (t, t + TMP_TRUNCATION_C),
            "possible_range": (t - TMP_MAX_ERROR_C, t + TMP_TRUNCATION_C + TMP_MAX_ERROR_C),
        },
        messages,
    )


def compare_tmp100(t1: int, t2: int) -> Result:
    diff = abs(t1 - t2)
    messages = []
    if diff > TMP_DIFF_LIMIT_C:
        messages.append(
            Message(
                Status.INFO,
                "Sensörler arasında belirgin fark var, sensörlerin yerleşimini kontrol edin",
            )
        )
    # Yalnız bilgi: sensörlerin geçerliliği hakkında OK/HATA hükmü vermez.
    return Result({"diff": diff}, Status.INFO, messages)


# --------------------------------------------------------------------------
# AD7949
# --------------------------------------------------------------------------
def decode_link_test(raw: int) -> Result:
    if raw == LINK_TEST_VALUE:
        return _result({}, [Message(Status.OK, "DXI bağlantısı ve adres çözümü çalışıyor")])
    return _result(
        {},
        [Message(Status.ERROR, f"DXI bağlantısında sorun var (beklenen {format_hex(LINK_TEST_VALUE)})")],
    )


# Hatasız bilinen STATUS değerleri: değer -> (durum, anlamı, ne yapmalı)
_ADC_STATUS_KNOWN = {
    0x00000000: (Status.WARN, "Hiç başlatılmamış", "START gönderin"),
    0x00000101: (Status.OK, "Çalışıyor, hata yok", "Normal"),
    0x00000100: (Status.OK, "Durdu, hata yok", "Normal (stop sonrası)"),
}
_INTERNAL_ERROR = ("iç yapı hatası", "STOP, sonra START; tekrarlıyorsa raporlayın")
# err_code -> (anlamı, ne yapmalı)
_ADC_ERRORS = {
    0x1: ("maske boş", "START verisini kontrol edin"),
    0x2: (
        "readback (ADC'nin geri okuduğu ayar beklenenle tutmuyor)",
        'SDO hattını kontrol edin ya da RB_EXPECT = "CURRENT" deneyin',
    ),
    0x8: ("timeout, SPI tarafı takıldı", "STOP, sonra START"),
    0x9: _INTERNAL_ERROR,
    0xA: _INTERNAL_ERROR,
    0xB: _INTERNAL_ERROR,
}
_ADC_STATUS_DEFINED_BITS = 0x1F3


def decode_adc_status(raw: int) -> Result:
    """Hatalar err/err_code bitlerinden tanınır; init_done ve busy sonucu değiştirmez.

    Böylece açılıştan sonra oluşan bir readback hatası (0x122 / 0x123) da HATA olur.
    """
    busy, err, code, init_done = raw & 1, raw >> 1 & 1, raw >> 4 & 0xF, raw >> 8 & 1
    messages = []
    if err:
        status = Status.ERROR
        if code in _ADC_ERRORS:
            text, action = _ADC_ERRORS[code]
        else:
            text, action = "tanımsız hata kodu", _INTERNAL_ERROR[1]
        meaning = f"Hata {code:X}: {text}"
        if code == 0x2:
            messages.append(
                Message(
                    Status.INFO,
                    "busy = 1: driver henüz durmamış"
                    if busy
                    else f"Art arda {ADC_ERR_LIMIT} kez (ERR_LIMIT) hatalı tarama oldu, driver durdu",
                )
            )
    elif raw in _ADC_STATUS_KNOWN:
        status, meaning, action = _ADC_STATUS_KNOWN[raw]
    else:
        status = Status.WARN
        meaning = "Tanımsız kombinasyon"
        action = f"Doğru adresi (0x{ADDR_ADC_STATUS:02X}) okuduğunuzu kontrol edip yeniden okuyun"
    if raw & ~_ADC_STATUS_DEFINED_BITS:
        messages.append(Message(Status.WARN, "Tanımlı olmayan bitler set"))

    bits = [
        ("[0]", "busy", str(busy), "tarama çalışıyor" if busy else "tarama çalışmıyor"),
        ("[1]", "err", str(err), "hata var, kanal değerlerine güvenme" if err else "hata yok"),
        ("[7:4]", "err_code", f"{code:X}", "ilk oluşan hatanın kodu" if code else "hata kodu yok"),
        (
            "[8]",
            "init_done",
            str(init_done),
            "power-up tamamlandı" if init_done else "power-up tamamlanmadı",
        ),
    ]
    values = {
        "busy": busy,
        "err": err,
        "err_code": code,
        "init_done": init_done,
        "bits": bits,
        "meaning": meaning,
        "action": action,
    }
    return Result(values, status, messages)


def expected_code(volts: float) -> int:
    """Beklenen ADC kodu; 2,5 V için ulaşılabilen en büyük kod (16383) döner."""
    return min(math.floor(volts * ADC_FULL_SCALE / ADC_VREF_V + 0.5), ADC_CODE_MASK)


def _check_adc_word(raw: int, not_measured: str) -> tuple[bool, list[Message]]:
    """Kanal ve sıcaklık word'lerinin ortak kontrolü: (kullanılabilir mi, mesajlar)."""
    if raw == 0:
        return False, [Message(Status.WARN, not_measured)]
    messages = []
    usable = bool(raw >> 31)
    if not usable:
        messages.append(Message(Status.ERROR, "Geçerli değil, değeri kullanmayın"))
    if raw & 0x7FFFFFFF & ~ADC_CODE_MASK:
        messages.append(Message(Status.WARN, "Beklenmeyen bitler set ([30:14] 0 olmalı)"))
    return usable, messages


def decode_adc_channel(raw: int, expected_v: float | None = None) -> Result:
    usable, messages = _check_adc_word(raw, "Kanal henüz ölçülmedi")
    if not usable:
        return _result({}, messages)

    code = raw & ADC_CODE_MASK
    values: dict[str, Any] = {"code": code, "volts": code * ADC_VREF_V / ADC_FULL_SCALE}
    if code == ADC_CODE_MASK:
        messages.append(
            Message(
                Status.WARN,
                "Tam skala / overrange (≥ 2,49985 V). Giriş 2,6 V'u geçmemeli",
            )
        )
    if expected_v is not None:
        expected = expected_code(expected_v)
        diff = code - expected
        values.update(expected_code=expected, diff_lsb=diff, diff_mv=diff * ADC_LSB_MV)
        if abs(diff) <= ADC_DIFF_OK_LSB:
            messages.append(Message(Status.OK, "Beklenen gerilimle uyumlu"))
        elif abs(diff) <= ADC_DIFF_WARN_LSB:
            messages.append(
                Message(Status.WARN, "%1 bölücü direnç toleransı ≈ ±80 kod olabilir")
            )
        else:
            messages.append(
                Message(Status.ERROR, f"Beklenen gerilimden fark {ADC_DIFF_WARN_LSB} LSB'den büyük")
            )
    return _result(values, messages)


def decode_adc_temperature(raw: int, cal_code: int = ADC_TEMP_CAL_CODE) -> Result:
    usable, messages = _check_adc_word(
        raw, "Henüz ölçülmedi (sıcaklık kapalı ya da START'tan sonra 5 ms geçmedi)"
    )
    if not usable:
        return _result({}, messages)
    code = raw & ADC_CODE_MASK
    return _result(
        {
            "code": code,
            "temp": ADC_TEMP_REF_C + (code - cal_code) / ADC_TEMP_CODES_PER_C,
            "vtemp_mv": code * ADC_LSB_MV,
        },
        messages,
    )


def decode_scan_counter(
    first: int, second: int, period_s: float = SCAN_DEFAULT_PERIOD_S
) -> Result:
    diff = (second - first) % 2**32
    rate = diff / period_s
    if diff == 0:
        messages = [Message(Status.ERROR, "Sayaç artmıyor, ADC taranmıyor")]
    elif SCAN_RATE_MIN <= rate <= SCAN_RATE_MAX:
        messages = [Message(Status.OK, "Tarama hızı normal")]
    else:
        messages = [
            Message(
                Status.WARN,
                f"Beklenen ≈{SCAN_RATE_NOMINAL} tarama/s ({SCAN_RATE_MIN}–{SCAN_RATE_MAX}); "
                "girilen süreyi de kontrol edin",
            )
        ]
    if second < first:
        messages.append(
            Message(Status.INFO, "İkinci okuma ilkinden küçük: sayaç taşmış kabul edildi")
        )
    return _result({"diff": diff, "rate": rate}, messages)
