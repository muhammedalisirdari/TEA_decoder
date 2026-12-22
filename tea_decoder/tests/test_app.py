"""Arayüz testleri. Ekran ya da Tkinter yoksa atlanır."""

import sys
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app  # noqa: E402


@pytest.fixture
def window():
    try:
        win = app.App()
    except tk.TclError as exc:
        pytest.skip(f"Ekran yok: {exc}")
    errors = []
    win.report_callback_exception = lambda *exc: errors.append(exc)
    win.update()
    yield win
    win.update()
    win.destroy()
    assert not errors


def contents(win):
    def walk(widget):
        yield widget
        for child in widget.winfo_children():
            yield from walk(child)

    win.update()
    return [
        w.get("1.0", "end") if isinstance(w, tk.Text) else w.get()
        for w in walk(win)
        if isinstance(w, (tk.Text, tk.Entry))
    ]


def test_reset_restores_every_field(window):
    initial = contents(window)
    for text in ("xyz", "123456789", "", "80002000", "5"):
        for tab in window.tabs:
            for item in tab.fields:
                item.var.set(text)
        window.update()
    assert contents(window) != initial
    window.reset_all()
    assert contents(window) == initial
    assert window.adc.cal.var.get() == "1855"
    assert window.adc.period.var.get() == "1"


def test_result_updates_while_typing(window):
    window.etc.raw.var.set("4C360100")
    assert "5 sa 30 dk 59 sn" in contents(window)


@pytest.mark.skipif(sys.platform != "win32", reason="Pencere yöneticisine bağlı")
def test_always_on_top(window):
    window.topmost.set(True)
    window._apply_topmost()
    window.update()
    assert window.wm_attributes("-topmost")
