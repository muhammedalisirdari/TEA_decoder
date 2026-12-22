"""DXI Hex Değer Çözücü: Tkinter arayüzü. Hesapların tamamı decoders.py içindedir."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any, Callable

import decoders as d
from decoders import Result, Status, fmt, format_hex

APP_TITLE = "DXI Hex Değer Çözücü"
WINDOW_SIZE = (650, 550)
WINDOW_MIN_SIZE = (560, 400)

STATUS_COLORS = {
    Status.INFO: "#555555",
    Status.OK: "#1B7F3B",
    Status.WARN: "#C25700",
    Status.ERROR: "#C62828",
}
FORMULA_BG = "#E4E4E4"
RESULT_BG = "#FFFFFF"
HINT_EMPTY = "Değer bekleniyor"

ETC_FORMULAS = """\
DXI'daki 4 bayt ters sıradadır: [31:24] = DS1683 0Ah (en düşük bayt) … [7:0] = 0Dh (en yüksek bayt)
ETC sayacı = bayt_ters(okunan)
Süre [s]   = ETC sayacı × 0,25
Doğruluk   : ±%5 (DS1683 RC zaman tabanı, tEI = 237,5…262,5 ms)
Status 0x08 = son I2C okuması başarılı"""

TMP_FORMULAS = """\
[7:0] = sıcaklık, işaretli 8 bit (ikiye tümleyen), doğrudan °C
°C = int8(okunan & 0xFF)        ([31:8] her zaman 0 olmalı)
Çözünürlük 1 °C. FPGA kesirli kısmı atar, yani gerçek sıcaklık T … T+0,94 °C arasındadır.
Sensör doğruluğu: tipik ±0,5 °C, en fazla ±2 °C (−25…85 °C)
Ölçülen: PCB / çip sıcaklığı (ortam havası değil)
Status 0x08 = son I2C okuması başarılı"""

CHANNEL_FORMULAS = """\
[31] = 1 → kanal en az bir kez ölçüldü (geçerli)   |   [30:14] her zaman 0
Kod      = okunan & 0x3FFF          (0 … 16383, straight binary)
Gerilim  = Kod × 2,5 / 16384 V      (1 kod = 152,6 µV)
Ölçme aralığı 0 … 2,5 V. Kod 16383 (0x3FFF) = tam skala ya da overrange.
Beklenen kod = round(V × 16384 / 2,5)"""

ADC_TEMP_FORMULAS = """\
[31] = 1 geçerli, [13:0] = ham sıcaklık kodu (AD7949 die sıcaklığı)
°C ≈ 25 + (Kod − Kal_kod) / 6,55
(Kal_kod varsayılan 1855; eğim 1 mV/°C = 6,55 kod/°C)
Yalnız tipik değerler (datasheet min/max vermez). Mutlak °C için bilinen bir sıcaklıkta okunan \
kodu kalibrasyon kodu olarak girin (tek nokta offset kalibrasyonu).
Ölçülen çipin iç sıcaklığıdır, ortamdan biraz yüksek olabilir."""

STATUS_NOTE = (
    "STATUS okuması hatayı temizlemez, yeni START temizler. "
    "Yapısal hatalardan (8, 9, A, B) sonra init_done = 0 olur."
)
SCAN_NOTE = (
    "Kanallardan önce ve sonra okunan iki değer eşitse, dört kanal aynı taramaya aittir.\n"
    "Süreyi elle tutuyorsanız 1 s yerine 10 s gibi uzun bir aralık daha güvenilir sonuç verir."
)
REFERENCE_COMMANDS = f"""\
0x{d.ADDR_ADC_CTRL_START:02X} ← 0x00020F01 : START, IN0–IN3, sıcaklık kapalı, sürekli mod
0x{d.ADDR_ADC_CTRL_START:02X} ← 0x00030F01 : START, IN0–IN3 + sıcaklık, sürekli mod (önce STOP, busy = 0 bekle)
0x{d.ADDR_ADC_CTRL_STOP:02X} ← 0x00000001 : STOP"""


def dxi(name: str, addr: int) -> str:
    return f"{name} (DXI 0x{addr:02X})"


# --------------------------------------------------------------------------
# Ortak bileşenler
# --------------------------------------------------------------------------
class AutoText(tk.Text):
    """Salt okunur, seçilebilir metin; yüksekliği içeriğe göre ayarlanır."""

    def __init__(self, parent: tk.Misc, font: str = "TkDefaultFont", bg: str = RESULT_BG):
        super().__init__(
            parent, width=1, height=1, wrap="word", font=font, bg=bg, fg="#111111",
            relief="flat", borderwidth=0, highlightthickness=0, padx=6, pady=3,
            takefocus=0, state="disabled", cursor="xterm",
        )
        for status, color in STATUS_COLORS.items():
            self.tag_configure(status.name, foreground=color)
        self._last_width = 0
        self.bind("<Configure>", self._on_configure)
        # Devre dışı Text bazı platformlarda tıklamayla odak almaz; Ctrl+C için gerekli.
        self.bind("<Button-1>", lambda _e: self.focus_set(), add="+")

    def set_lines(self, lines: list[str], messages: list[d.Message] = []) -> None:
        self.configure(state="normal")
        self.delete("1.0", "end")
        parts = [(line, "") for line in lines] + [(m.text, m.status.name) for m in messages]
        for i, (text, tag) in enumerate(parts):
            self.insert("end", ("\n" if i else "") + text, tag)
        self.configure(state="disabled")
        self._fit()

    def _on_configure(self, event: tk.Event) -> None:
        if event.width != self._last_width:
            self._last_width = event.width
            self._fit()

    def _fit(self) -> None:
        if self.winfo_width() > 1:
            lines = int(self.tk.call(self._w, "count", "-update", "-displaylines", "1.0", "end"))
        else:
            lines = int(self.index("end-1c").split(".")[0])
        if lines != int(self.cget("height")):
            self.configure(height=max(lines, 1))


def readonly_entry(parent: tk.Misc, var: tk.StringVar, bg: str, **options: Any) -> tk.Entry:
    return tk.Entry(
        parent, textvariable=var, state="readonly", readonlybackground=bg, relief="flat",
        borderwidth=0, highlightthickness=0, takefocus=0, **options,
    )


class ScrollFrame(ttk.Frame):
    """Dikey kaydırılabilen çerçeve; içerik `body` içine konur."""

    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        bg = ttk.Style(self).lookup("TFrame", "background") or self.winfo_toplevel().cget("bg")
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg=bg)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas, padding=8)
        window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind(
            "<Configure>",
            lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.bind(
            "<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width)
        )

    def scroll(self, units: int) -> None:
        if self.body.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(units, "units")

    def show(self, widget: tk.Misc) -> None:
        """Odaklanan alan görünür bölgede değilse oraya kaydırır."""
        total = self.body.winfo_height()
        visible = self.canvas.winfo_height()
        top = widget.winfo_rooty() - self.body.winfo_rooty()
        bottom = top + widget.winfo_height()
        view_top = self.canvas.canvasy(0)
        margin = 50
        if top < view_top:
            self.canvas.yview_moveto(max(top - margin, 0) / total)
        elif bottom > view_top + visible:
            self.canvas.yview_moveto((bottom + margin - visible) / total)


class InputField(ttk.Frame):
    """Etiket + giriş alanı + altında normalize değer / ipucu / hata satırı."""

    def __init__(
        self,
        parent: tk.Misc,
        label: str,
        parse: Callable[[str], Any],
        on_change: Callable[[], None],
        *,
        show: Callable[[Any], str] = lambda _value: "",
        hint: str = HINT_EMPTY,
        default: str = "",
    ):
        super().__init__(parent)
        self._parse, self._show, self._hint = parse, show, hint
        self._on_change, self.default = on_change, default
        self.value: Any = None
        self.var = tk.StringVar(self, default)
        self._note = tk.StringVar(self)

        self.columnconfigure(0, weight=1)
        ttk.Label(self, text=label).grid(row=0, column=0, sticky="w")
        self.entry = ttk.Entry(self, textvariable=self.var, font="AppInput", width=14)
        self.entry.grid(row=1, column=0, sticky="ew")
        bg = ttk.Style(self).lookup("TFrame", "background") or self.winfo_toplevel().cget("bg")
        self._note_entry = readonly_entry(self, self._note, bg, font="AppNote", width=14)
        self._note_entry.grid(row=2, column=0, sticky="ew")

        self._refresh()
        self.var.trace_add("write", self._changed)

    def _refresh(self) -> None:
        color = STATUS_COLORS[Status.INFO]
        try:
            self.value = self._parse(self.var.get())
            note = self._hint if self.value is None else self._show(self.value)
        except d.InputError as exc:
            self.value, note, color = None, str(exc), STATUS_COLORS[Status.ERROR]
        self._note.set(note)
        self._note_entry.configure(fg=color)

    def _changed(self, *_args: str) -> None:
        self._refresh()
        self._on_change()

    def reset(self) -> None:
        self.var.set(self.default)


class ResultView(tk.Frame):
    """Durum rozeti, isteğe bağlı büyük sonuç satırı ve ayrıntı metni."""

    def __init__(self, parent: tk.Misc, headline: bool = True):
        super().__init__(parent, bg=RESULT_BG, highlightthickness=1, highlightbackground="#BBBBBB")
        self.columnconfigure(0, weight=1)
        self._badge = tk.StringVar(self)
        self._headline = tk.StringVar(self)
        self._badge_entry = readonly_entry(
            self, self._badge, RESULT_BG, fg="white", font="AppBadge", width=7, justify="center"
        )
        self._badge_entry.grid(row=0, column=1, sticky="ne", padx=4, pady=4, ipady=2)
        self._text = AutoText(self)
        self._headline_entry = None
        if headline:
            self._headline_entry = readonly_entry(
                self, self._headline, RESULT_BG, font="AppBig", width=8
            )
            self._headline_entry.grid(row=0, column=0, sticky="ew", padx=6, pady=(4, 0))
            self._text.grid(row=1, column=0, columnspan=2, sticky="ew")
        else:
            self._text.grid(row=0, column=0, sticky="ew", pady=2)

    def clear(self) -> None:
        self._badge.set("")
        self._badge_entry.configure(readonlybackground=RESULT_BG)
        self._headline.set("")
        self._text.set_lines([])

    def show(self, result: Result, headline: str = "", lines: list[str] = []) -> None:
        color = STATUS_COLORS[result.status]
        self._badge.set(result.status.label)
        self._badge_entry.configure(
            readonlybackground=color if result.status.label else RESULT_BG
        )
        self._headline.set(headline)
        if self._headline_entry:
            self._headline_entry.configure(fg=color)
        self._text.set_lines(lines, result.messages)


# --------------------------------------------------------------------------
# Sekmeler
# --------------------------------------------------------------------------
class Tab(ScrollFrame):
    """Giriş alanlarını kaydeden sekme; reset hepsini varsayılana döndürür."""

    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        self.fields: list[InputField] = []

    def reset(self) -> None:
        for item in self.fields:
            item.reset()
        self.canvas.yview_moveto(0)

    def field(self, parent: tk.Misc, label: str, parse, on_change, **options) -> InputField:
        item = InputField(parent, label, parse, on_change, **options)
        item.entry.bind("<FocusIn>", lambda _e: self.show(item), add="+")
        self.fields.append(item)
        return item

    def hex_field(self, parent: tk.Misc, label: str, on_change, **options) -> InputField:
        return self.field(parent, label, d.parse_hex, on_change, show=format_hex, **options)

    @staticmethod
    def group(parent: tk.Misc, title: str) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text=title, padding=6)
        frame.pack(fill="x", pady=(0, 8))
        return frame

    @staticmethod
    def info(parent: tk.Misc, text: str, title: str = "Formüller", mono: bool = True) -> None:
        box = tk.Frame(parent, bg=FORMULA_BG, highlightthickness=1, highlightbackground="#BBBBBB")
        box.pack(fill="x", pady=(0, 6))
        if title:
            tk.Label(box, text=title, bg=FORMULA_BG, font="AppBold").pack(anchor="w", padx=5)
        body = AutoText(box, font="AppMono" if mono else "TkDefaultFont", bg=FORMULA_BG)
        body.pack(fill="x")
        body.set_lines(text.split("\n"))

    @staticmethod
    def row(parent: tk.Misc, columns: int = 2) -> ttk.Frame:
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=(0, 4))
        for i in range(columns):
            frame.columnconfigure(i, weight=1, uniform="col")
        return frame

    @staticmethod
    def place(*fields: InputField) -> None:
        for i, item in enumerate(fields):
            item.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))

    @staticmethod
    def result(parent: tk.Misc, headline: bool = True) -> ResultView:
        view = ResultView(parent, headline)
        view.pack(fill="x", pady=(0, 6))
        return view


def show_i2c_status(view: ResultView, raw: int | None, name: str) -> Result | None:
    """Status sonucunu gösterir; status girilmemişse alanı boş bırakır."""
    if raw is None:
        view.clear()
        return None
    result = d.decode_i2c_status(raw, name)
    view.show(result)
    return result


class EtcTab(Tab):
    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        self.info(self.body, ETC_FORMULAS)
        row = self.row(self.body)
        self.raw = self.hex_field(row, dxi("ETC değeri", d.ADDR_ETC_VALUE), self.update_view)
        self.i2c = self.hex_field(
            row, dxi("ETC status", d.ADDR_ETC_STATUS), self.update_view, hint=""
        )
        self.place(self.raw, self.i2c)
        ttk.Label(self.body, text="Süre", font="AppBold").pack(anchor="w")
        self.view = self.result(self.body)
        ttk.Label(self.body, text="I2C durumu", font="AppBold").pack(anchor="w")
        self.i2c_view = self.result(self.body, headline=False)

    def update_view(self) -> None:
        i2c = show_i2c_status(self.i2c_view, self.i2c.value, "ETC")
        if self.raw.value is None:
            self.view.clear()
            return
        result = d.apply_i2c_status(d.decode_etc(self.raw.value), i2c)
        v = result.values
        low, high = v["min_seconds"], v["max_seconds"]
        self.view.show(
            result,
            d.format_duration(v["seconds"]),
            [
                f"Bayt sırası çevrilmiş: {format_hex(v['etc'])} = {v['etc']}",
                f"Toplam: {fmt(v['hours'], 2)} saat = {fmt(v['seconds'])} s",
                f"±%5 aralığı: {d.format_duration(low)} … {d.format_duration(high)}",
            ],
        )


class TemperatureTab(Tab):
    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        self.info(self.body, TMP_FORMULAS)
        row = self.row(self.body)
        self.sensors = []
        for i, (name, i2c_addr, value_addr, status_addr) in enumerate(
            (
                ("TMP1", d.TMP1_I2C_ADDR, d.ADDR_TMP1_VALUE, d.ADDR_TMP1_STATUS),
                ("TMP2", d.TMP2_I2C_ADDR, d.ADDR_TMP2_VALUE, d.ADDR_TMP2_STATUS),
            )
        ):
            box = ttk.LabelFrame(row, text=f"{name} (I2C 0x{i2c_addr:02X})", padding=6)
            box.grid(row=0, column=i, sticky="new", padx=(0 if i == 0 else 8, 0))
            raw = self.hex_field(box, dxi(f"{name} değeri", value_addr), self.update_view)
            raw.pack(fill="x")
            i2c = self.hex_field(
                box, dxi(f"{name} status", status_addr), self.update_view, hint=""
            )
            i2c.pack(fill="x", pady=(0, 4))
            view = self.result(box)
            ttk.Label(box, text="I2C durumu", font="AppBold").pack(anchor="w")
            i2c_view = self.result(box, headline=False)
            self.sensors.append((name, raw, i2c, view, i2c_view))
        ttk.Label(self.body, text="Sensörler arası fark", font="AppBold").pack(anchor="w")
        self.diff_view = self.result(self.body)

    def update_view(self) -> None:
        temps = []
        for name, raw, i2c, view, i2c_view in self.sensors:
            i2c_result = show_i2c_status(i2c_view, i2c.value, name)
            if raw.value is None:
                view.clear()
                continue
            result = d.apply_i2c_status(d.decode_tmp100(raw.value), i2c_result)
            v = result.values
            temps.append(v["temp"])
            view.show(
                result,
                f"{v['temp']} °C",
                [
                    "Gerçek aralık: {} … {} °C".format(*map(fmt, v["true_range"])),
                    "Sensör hatasıyla: {} … {} °C".format(*map(fmt, v["possible_range"])),
                ],
            )
        if len(temps) == 2:
            result = d.compare_tmp100(*temps)
            self.diff_view.show(result, f"|TMP1 − TMP2| = {result.values['diff']} °C")
        else:
            self.diff_view.clear()


class AdcTab(Tab):
    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        self._build_link()
        self._build_status()
        self._build_channels()
        self._build_temperature()
        self._build_scan()
        self.info(self.body, REFERENCE_COMMANDS, title="Referans komutlar")

    # Bağlantı testi
    def _build_link(self) -> None:
        box = self.group(self.body, "Bağlantı testi")
        self.link = self.hex_field(
            box, dxi("Test değeri", d.ADDR_LINK_TEST), self.update_link
        )
        self.link.pack(fill="x", pady=(0, 4))
        self.link_view = self.result(box, headline=False)

    def update_link(self) -> None:
        if self.link.value is None:
            self.link_view.clear()
        else:
            self.link_view.show(d.decode_link_test(self.link.value))

    # STATUS
    def _build_status(self) -> None:
        box = self.group(self.body, "STATUS")
        self.status = self.hex_field(box, dxi("STATUS", d.ADDR_ADC_STATUS), self.update_status)
        self.status.pack(fill="x", pady=(0, 4))
        self.status_view = self.result(box, headline=False)
        self.info(box, STATUS_NOTE, title="", mono=False)

    def update_status(self) -> None:
        if self.status.value is None:
            self.status_view.clear()
            return
        result = d.decode_adc_status(self.status.value)
        v = result.values
        self.status_view.show(
            result,
            lines=[
                f"Anlamı: {v['meaning']}",
                f"Ne yapmalı: {v['action']}",
                *(f"{bit} {name} = {value} → {text}" for bit, name, value, text in v["bits"]),
            ],
        )

    # Kanallar
    def _build_channels(self) -> None:
        box = self.group(self.body, "Kanallar IN0–IN3")
        self.info(box, CHANNEL_FORMULAS)
        self.channels = []
        for i, addr in enumerate(d.ADDR_ADC_CHANNELS):

            def update(index: int = i) -> None:
                self.update_channel(index)

            row = self.row(box)
            raw = self.hex_field(row, dxi(f"IN{i}", addr), update)
            expected = self.field(
                row, "Beklenen gerilim [V]", d.parse_expected_voltage, update, hint="İsteğe bağlı"
            )
            self.place(raw, expected)
            self.channels.append((raw, expected, self.result(box)))

    def update_channel(self, index: int) -> None:
        raw, expected, view = self.channels[index]
        if raw.value is None:
            view.clear()
            return
        result = d.decode_adc_channel(raw.value, expected.value)
        v = result.values
        headline, lines = "—", []
        if v:
            headline = f"{fmt(v['volts'], 4)} V"
            lines = [f"{fmt(v['volts'] * 1000, 2)} mV,  kod {v['code']} (0x{v['code']:04X})"]
        if "diff_lsb" in v:
            lines.append(
                f"Beklenen kod {v['expected_code']},  fark {fmt(v['diff_lsb'], 0, sign=True)} LSB "
                f"({fmt(v['diff_mv'], 2, sign=True)} mV)"
            )
        view.show(result, headline, lines)

    # Sıcaklık
    def _build_temperature(self) -> None:
        box = self.group(self.body, "Sıcaklık (AD7949 iç sensörü)")
        self.info(box, ADC_TEMP_FORMULAS)
        row = self.row(box)
        self.temp = self.hex_field(
            row, dxi("Sıcaklık", d.ADDR_ADC_TEMPERATURE), self.update_temperature
        )
        self.cal = self.field(
            row,
            "Kalibrasyon kodu (25 °C'deki kod)",
            d.parse_cal_code,
            self.update_temperature,
            hint="Kalibrasyon kodu girin",
            default=str(d.ADC_TEMP_CAL_CODE),
        )
        self.place(self.temp, self.cal)
        self.temp_view = self.result(box)

    def update_temperature(self) -> None:
        if self.temp.value is None or self.cal.value is None:
            self.temp_view.clear()
            return
        result = d.decode_adc_temperature(self.temp.value, self.cal.value)
        v = result.values
        headline, lines = "—", []
        if v:
            headline = f"{fmt(v['temp'], 1)} °C"
            lines = [f"Kod {v['code']} (0x{v['code']:04X}),  Vtemp = {fmt(v['vtemp_mv'], 2)} mV"]
        self.temp_view.show(result, headline, lines)

    # Tarama sayacı
    def _build_scan(self) -> None:
        box = self.group(self.body, dxi("Tarama sayacı", d.ADDR_ADC_SCAN_COUNT))
        row = self.row(box, 3)
        self.first = self.hex_field(row, "İlk okuma", self.update_scan)
        self.second = self.hex_field(row, "İkinci okuma", self.update_scan)
        self.period = self.field(
            row,
            "Aradaki süre [s]",
            d.parse_period,
            self.update_scan,
            hint="Süre girin",
            default=str(d.SCAN_DEFAULT_PERIOD_S),
        )
        self.place(self.first, self.second, self.period)
        self.scan_view = self.result(box)
        self.info(box, SCAN_NOTE, title="", mono=False)

    def update_scan(self) -> None:
        inputs = (self.first.value, self.second.value, self.period.value)
        if None in inputs:
            self.scan_view.clear()
            return
        result = d.decode_scan_counter(*inputs)
        v = result.values
        self.scan_view.show(result, f"{fmt(v['rate'], 1)} tarama/s", [f"Fark: {v['diff']} tarama"])


# --------------------------------------------------------------------------
# Ana pencere
# --------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        scale = max(self.winfo_fpixels("1i") / 96, 1)
        width, height = (round(n * scale) for n in WINDOW_SIZE)
        self.geometry(f"{width}x{height}")
        self.minsize(*(round(n * scale) for n in WINDOW_MIN_SIZE))
        self._create_fonts()

        bottom = ttk.Frame(self, padding=(8, 4, 8, 8))
        bottom.pack(side="bottom", fill="x")
        self.topmost = tk.BooleanVar(self, False)
        ttk.Checkbutton(
            bottom, text="Her zaman üstte", variable=self.topmost, command=self._apply_topmost
        ).pack(side="left")
        ttk.Button(bottom, text="Her şeyi sıfırla", command=self.reset_all).pack(side="right")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.etc = EtcTab(self.notebook)
        self.temperature = TemperatureTab(self.notebook)
        self.adc = AdcTab(self.notebook)
        self.tabs = (self.etc, self.temperature, self.adc)
        for tab, title in zip(self.tabs, ("ETC", "Sıcaklık (TMP100)", "AD7949")):
            self.notebook.add(tab, text=title)

        self.bind_all("<MouseWheel>", self._on_wheel)
        self.bind_all("<Button-4>", lambda _e: self._scroll(-3))
        self.bind_all("<Button-5>", lambda _e: self._scroll(3))
        self.etc.raw.entry.focus_set()

    def _create_fonts(self) -> None:
        base = tkfont.nametofont("TkDefaultFont").actual()["family"]
        mono = tkfont.nametofont("TkFixedFont").actual()["family"]
        # Referanslar saklanmazsa Tk adlandırılmış fontları siler.
        self._fonts = [
            tkfont.Font(self, name=name, family=family, size=size, weight=weight)
            for name, family, size, weight in (
                ("AppInput", mono, 12, "normal"),
                ("AppNote", base, 9, "normal"),
                ("AppMono", mono, 9, "normal"),
                ("AppBold", base, 9, "bold"),
                ("AppBadge", base, 10, "bold"),
                ("AppBig", base, 18, "bold"),
            )
        ]

    def _apply_topmost(self) -> None:
        self.wm_attributes("-topmost", self.topmost.get())

    def _on_wheel(self, event: tk.Event) -> None:
        self._scroll(-3 if event.delta > 0 else 3)

    def _scroll(self, units: int) -> None:
        self.tabs[self.notebook.index("current")].scroll(units)

    def reset_all(self) -> None:
        for tab in self.tabs:
            tab.reset()


def enable_high_dpi() -> None:
    """Windows'ta ölçeklenmiş ekranlarda bulanık görüntüyü önler."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def main() -> None:
    enable_high_dpi()
    App().mainloop()


if __name__ == "__main__":
    main()
