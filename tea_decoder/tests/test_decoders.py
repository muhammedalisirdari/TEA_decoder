import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import decoders as d  # noqa: E402
from decoders import Status  # noqa: E402


def texts(result):
    return " | ".join(m.text for m in result.messages)


# --- Giriş ----------------------------------------------------------------
@pytest.mark.parametrize(
    "text, value",
    [
        ("0x4C360100", 0x4C360100),
        ("4C360100", 0x4C360100),
        ("4c360100", 0x4C360100),
        ("4C 36 01 00", 0x4C360100),
        ("4C_36_01_00", 0x4C360100),
        (" 0X4C360100\n", 0x4C360100),
        ("08", 8),
        ("0x8", 8),
        ("1D", 0x1D),
        ("0", 0),
    ],
)
def test_parse_hex(text, value):
    assert d.parse_hex(text) == value


def test_format_hex():
    assert d.format_hex(d.parse_hex("1D")) == "0x0000001D"


@pytest.mark.parametrize("text", ["", "   ", "_"])
def test_parse_hex_empty(text):
    assert d.parse_hex(text) is None


@pytest.mark.parametrize("text", ["xyz", "123456789", "0x", "0x0x12", "-1", "1,5", "ı", "١"])
def test_parse_hex_invalid(text):
    with pytest.raises(d.InputError):
        d.parse_hex(text)


@pytest.mark.parametrize("text, value", [("1,25", 1.25), ("1.25", 1.25), (" 2 ", 2), ("", None)])
def test_parse_decimal(text, value):
    assert d.parse_decimal(text) == value


@pytest.mark.parametrize("text", ["abc", "nan", "inf", "1e3", "1.2,3", ",", "-"])
def test_parse_decimal_invalid(text):
    with pytest.raises(d.InputError):
        d.parse_decimal(text)


@pytest.mark.parametrize("text", ["-0,1", "2,51"])
def test_expected_voltage_range(text):
    with pytest.raises(d.InputError):
        d.parse_expected_voltage(text)


@pytest.mark.parametrize("text", ["0", "-1"])
def test_period_must_be_positive(text):
    with pytest.raises(d.InputError):
        d.parse_period(text)


def test_cal_code():
    assert d.parse_cal_code("1855") == d.parse_cal_code("0x73F") == 1855
    assert d.parse_cal_code("") is None
    for bad in ("73F", "16384", "18,5", "9" * 5000):
        with pytest.raises(d.InputError):
            d.parse_cal_code(bad)


@pytest.mark.parametrize(
    "value, kwargs, text",
    [
        (1.25, {"decimals": 4}, "1,2500"),
        (19859.0, {}, "19859"),
        (0.25, {}, "0,25"),
        (100, {}, "100"),
        (-0.01, {"decimals": 1}, "0,0"),
        (84, {"decimals": 0, "sign": True}, "+84"),
        (-84, {"decimals": 0, "sign": True}, "-84"),
    ],
)
def test_fmt(value, kwargs, text):
    assert d.fmt(value, **kwargs) == text


# --- ETC ------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw, etc, seconds, duration",
    [
        (0x4C360100, 79436, 19859, "5 sa 30 dk 59 sn"),
        (0x10000000, 16, 4, "4 sn"),
        (0x40380000, 14400, 3600, "1 sa"),
        (0x00000000, 0, 0, "0 sn"),
    ],
)
def test_etc(raw, etc, seconds, duration):
    r = d.decode_etc(raw)
    assert r.values["etc"] == etc
    assert r.values["seconds"] == seconds
    assert d.format_duration(r.values["seconds"]) == duration
    assert r.values["min_seconds"] == pytest.approx(seconds * 0.95)
    assert r.values["max_seconds"] == pytest.approx(seconds * 1.05)
    assert r.status == Status.OK


def test_etc_saturated():
    r = d.decode_etc(0xFFFFFFFF)
    assert r.status == Status.WARN
    assert "doyuma" in texts(r)


@pytest.mark.parametrize(
    "seconds, text",
    [(0.25, "0,25 sn"), (59.999, "1 dk"), (90061, "1 gün 1 sa 1 dk 1 sn"), (86405, "1 gün 5 sn")],
)
def test_duration(seconds, text):
    assert d.format_duration(seconds) == text


@pytest.mark.parametrize(
    "raw, status, part",
    [
        (0x08, Status.OK, "başarılı, değer güncel"),
        (0x00, Status.WARN, "Henüz başarılı okuma yok"),
        (0x20, Status.ERROR, "I2C hatası"),
        (0x108, Status.WARN, "Üst bitler"),
        (0x120, Status.ERROR, "Üst bitler"),
    ],
)
def test_i2c_status(raw, status, part):
    r = d.decode_i2c_status(raw)
    assert r.status == status
    assert part in texts(r)


def test_bad_i2c_status_raises_value_status():
    value = d.decode_etc(0x10000000)
    assert d.apply_i2c_status(value, None) is value
    assert d.apply_i2c_status(value, d.decode_i2c_status(0x08)) is value
    assert d.apply_i2c_status(value, d.decode_i2c_status(0x20)).status == Status.ERROR


# --- TMP100 ---------------------------------------------------------------
@pytest.mark.parametrize(
    "raw, temp, status",
    [
        (0x1D, 29, Status.OK),
        (0x19, 25, Status.OK),
        (0x50, 80, Status.OK),
        (0x00, 0, Status.OK),
        (0xFF, -1, Status.OK),
        (0xF6, -10, Status.OK),
        (0xC9, -55, Status.OK),
        (0xC8, -56, Status.WARN),
        (0x7D, 125, Status.OK),
        (0x7F, 127, Status.WARN),
        (0x0000011D, 29, Status.WARN),
    ],
)
def test_tmp100(raw, temp, status):
    r = d.decode_tmp100(raw)
    assert r.values["temp"] == temp
    assert r.status == status
    assert r.values["true_range"] == pytest.approx((temp, temp + 0.94))
    assert r.values["possible_range"] == pytest.approx((temp - 2, temp + 2.94))


def test_tmp100_compare():
    assert d.compare_tmp100(25, 30).messages == []
    r = d.compare_tmp100(-1, 5)
    assert r.values["diff"] == 6
    assert r.status == Status.INFO
    assert "belirgin fark" in texts(r)


# --- AD7949 ---------------------------------------------------------------
def test_link():
    assert d.decode_link_test(0x89ABCDEF).status == Status.OK
    assert d.decode_link_test(0x89ABCDEE).status == Status.ERROR


@pytest.mark.parametrize(
    "raw, status, meaning, action",
    [
        (0x000, Status.WARN, "Hiç başlatılmamış", "START gönderin"),
        (0x101, Status.OK, "Çalışıyor, hata yok", "Normal"),
        (0x100, Status.OK, "Durdu, hata yok", "stop sonrası"),
        (0x012, Status.ERROR, "Hata 1: maske boş", "START verisini"),
        (0x022, Status.ERROR, "Hata 2: readback", "SDO hattını"),
        (0x023, Status.ERROR, "Hata 2: readback", "SDO hattını"),
        (0x082, Status.ERROR, "Hata 8: timeout", "STOP, sonra START"),
        (0x092, Status.ERROR, "Hata 9: iç yapı", "raporlayın"),
        (0x0A2, Status.ERROR, "Hata A: iç yapı", "raporlayın"),
        (0x0B2, Status.ERROR, "Hata B: iç yapı", "raporlayın"),
        # init_done = 1 iken oluşan hatalar da tanınır
        (0x122, Status.ERROR, "Hata 2: readback", "SDO hattını"),
        (0x123, Status.ERROR, "Hata 2: readback", "SDO hattını"),
        (0x052, Status.ERROR, "Hata 5: tanımsız", "raporlayın"),
        (0x001, Status.WARN, "Tanımsız kombinasyon", "yeniden okuyun"),
        (0x120, Status.WARN, "Tanımsız kombinasyon", "yeniden okuyun"),
        (0x80000101, Status.WARN, "Tanımsız kombinasyon", "yeniden okuyun"),
    ],
)
def test_adc_status(raw, status, meaning, action):
    r = d.decode_adc_status(raw)
    assert r.status == status
    assert meaning in r.values["meaning"]
    assert action in r.values["action"]


def test_adc_status_bits():
    v = d.decode_adc_status(0x1B3).values
    assert (v["busy"], v["err"], v["err_code"], v["init_done"]) == (1, 1, 0xB, 1)
    assert [b[1] for b in v["bits"]] == ["busy", "err", "err_code", "init_done"]


def test_adc_status_err_limit_note():
    assert "ERR_LIMIT" in texts(d.decode_adc_status(0x122))
    assert "ERR_LIMIT" not in texts(d.decode_adc_status(0x123))


@pytest.mark.parametrize(
    "raw, code, volts, status",
    [
        (0x80000000, 0, 0, Status.OK),
        (0x80000003, 3, 0.00046, Status.OK),
        (0x80002000, 8192, 1.25, Status.OK),
        (0x80003333, 13107, 2.0, Status.OK),
        (0x80003EB8, 16056, 2.45, Status.OK),
        (0x80003FFF, 16383, 2.49985, Status.WARN),
        (0x80006000, 8192, 1.25, Status.WARN),
    ],
)
def test_channel(raw, code, volts, status):
    r = d.decode_adc_channel(raw)
    assert r.values["code"] == code
    assert r.values["volts"] == pytest.approx(volts, abs=1e-4)
    assert r.status == status


@pytest.mark.parametrize(
    "raw, status, part",
    [(0, Status.WARN, "ölçülmedi"), (0x2000, Status.ERROR, "Geçerli değil")],
)
def test_channel_unusable(raw, status, part):
    r = d.decode_adc_channel(raw, 1.25)
    assert r.status == status
    assert part in texts(r)
    assert r.values == {}


def test_channel_overrange():
    assert "overrange" in texts(d.decode_adc_channel(0x80003FFF))


@pytest.mark.parametrize(
    "code, diff, status",
    [
        (8192, 0, Status.OK),
        (8202, 10, Status.OK),
        (8182, -10, Status.OK),
        (8203, 11, Status.WARN),
        (8276, 84, Status.WARN),
        (8292, 100, Status.WARN),
        (8293, 101, Status.ERROR),
        (8091, -101, Status.ERROR),
    ],
)
def test_channel_expected(code, diff, status):
    r = d.decode_adc_channel(0x80000000 | code, 1.25)
    assert r.values["expected_code"] == 8192
    assert r.values["diff_lsb"] == diff
    assert r.values["diff_mv"] == pytest.approx(diff * 2500 / 16384)
    assert r.status == status


def test_expected_code_limits():
    assert d.expected_code(0) == 0
    assert d.expected_code(2.5) == 16383


@pytest.mark.parametrize(
    "raw, temp", [(0x800006FE, 15.1), (0x8000073F, 25.0), (0x80000780, 34.9), (0x80000845, 65.0)]
)
def test_adc_temperature(raw, temp):
    r = d.decode_adc_temperature(raw)
    assert round(r.values["temp"], 1) == temp
    assert r.status == Status.OK


def test_adc_temperature_calibration_and_vtemp():
    r = d.decode_adc_temperature(0x8000073F, 1900)
    assert r.values["temp"] == pytest.approx(25 - 45 / 6.55)
    assert r.values["vtemp_mv"] == pytest.approx(283.05, abs=0.01)


def test_adc_temperature_unusable():
    r = d.decode_adc_temperature(0)
    assert r.status == Status.WARN and "ölçülmedi" in texts(r)
    assert d.decode_adc_temperature(0x73F).status == Status.ERROR


@pytest.mark.parametrize(
    "first, second, period, diff, status",
    [
        (0, 1000, 1, 1000, Status.OK),
        (0, 800, 1, 800, Status.OK),
        (0, 1200, 1, 1200, Status.OK),
        (0, 799, 1, 799, Status.WARN),
        (0, 1201, 1, 1201, Status.WARN),
        (0, 10000, 10, 10000, Status.OK),
        (5, 5, 1, 0, Status.ERROR),
        (0xFFFFFE0C, 0x1F4, 1, 1000, Status.OK),  # taşma
    ],
)
def test_scan_counter(first, second, period, diff, status):
    r = d.decode_scan_counter(first, second, period)
    assert r.values["diff"] == diff
    assert r.values["rate"] == pytest.approx(diff / period)
    assert r.status == status
