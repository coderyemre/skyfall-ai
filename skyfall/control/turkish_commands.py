"""Zero-latency Turkish fast command router for unambiguous standalone desktop actions."""

from __future__ import annotations

import re
from typing import Optional

from skyfall.models.actions import ActionType, DesktopAction


def tr_lower(text: str) -> str:
    """Proper Turkish case folding ('İ' -> 'i', 'I' -> 'ı') and punctuation/whitespace cleanup."""
    folded = (
        text.replace("İ", "i")
        .replace("I", "ı")
        .lower()
        .replace("\u0307", "")
    )
    # Remove common punctuation while preserving Turkish letters and digits
    folded = re.sub(r"[^\w\sçğıöşü]", " ", folded, flags=re.UNICODE)
    folded = re.sub(r"\s+", " ", folded).strip()
    return folded


def _hotkey(keys: list[str], label: str, confirm: bool = False) -> list[DesktopAction]:
    return [
        DesktopAction(
            action=ActionType.HOTKEY,
            keys=keys,
            label=label,
            thought=f"Türkçe hızlı komut: {label}",
            requires_confirmation=confirm,
        )
    ]


def _press(key: str, label: str) -> list[DesktopAction]:
    return [
        DesktopAction(
            action=ActionType.PRESS_KEY,
            keys=[key],
            text=key,
            label=label,
            thought=f"Türkçe hızlı komut: {label}",
        )
    ]


def _scroll(dy: int, label: str) -> list[DesktopAction]:
    return [
        DesktopAction(
            action=ActionType.SCROLL,
            scroll_dy=dy,
            label=label,
            thought=f"Türkçe hızlı komut: {label}",
        )
    ]


def _win_run(command: str, label: str) -> list[DesktopAction]:
    return [
        DesktopAction(
            action=ActionType.HOTKEY,
            keys=["win", "r"],
            label="Çalıştır penceresi",
            thought=f"Türkçe hızlı komut: {label}",
        ),
        DesktopAction(action=ActionType.WAIT, duration_sec=0.35, label="Çalıştır bekleniyor"),
        DesktopAction(
            action=ActionType.TYPE_TEXT,
            text=command,
            press_enter=True,
            label=label,
        ),
    ]


# Reject phrases indicating multi-step or open-ended instructions that belong to an AI model
_COMPOUND_MARKERS: tuple[str, ...] = (
    " ve ",
    " sonra ",
    " ardından ",
    " ardindan ",
    " yazıp ",
    " yazip ",
    " ara ",
    " arat",
    " bul",
    " tıkla",
    " tikla",
)

# Exact normalized Turkish command phrases -> instant action sequences
_FAST_COMMANDS: dict[str, tuple[str, object]] = {
    # Windows shell & apps
    "masaüstünü göster": ("hotkey", (["win", "d"], "Masaüstünü göster", False)),
    "masaustunu goster": ("hotkey", (["win", "d"], "Masaüstünü göster", False)),
    "dosya gezginini aç": ("hotkey", (["win", "e"], "Dosya Gezgini aç", False)),
    "dosya gezginini ac": ("hotkey", (["win", "e"], "Dosya Gezgini aç", False)),
    "dosya gezgini": ("hotkey", (["win", "e"], "Dosya Gezgini aç", False)),
    "ayarları aç": ("hotkey", (["win", "i"], "Windows Ayarları aç", False)),
    "ayarlari ac": ("hotkey", (["win", "i"], "Windows Ayarları aç", False)),
    "görev yöneticisini aç": ("hotkey", (["ctrl", "shift", "esc"], "Görev Yöneticisi aç", False)),
    "gorev yoneticisini ac": ("hotkey", (["ctrl", "shift", "esc"], "Görev Yöneticisi aç", False)),
    "başlat menüsünü aç": ("press", ("win", "Başlat menüsü")),
    "baslat menusunu ac": ("press", ("win", "Başlat menüsü")),
    "hesap makinesini aç": ("run", ("calc", "Hesap Makinesi aç")),
    "hesap makinesini ac": ("run", ("calc", "Hesap Makinesi aç")),
    "not defterini aç": ("run", ("notepad", "Not Defteri aç")),
    "not defterini ac": ("run", ("notepad", "Not Defteri aç")),
    "terminali aç": ("run", ("wt", "Windows Terminal aç")),
    "terminali ac": ("run", ("wt", "Windows Terminal aç")),
    "komut istemini aç": ("run", ("cmd", "Komut İstemi aç")),
    "komut istemini ac": ("run", ("cmd", "Komut İstemi aç")),
    # Browser / tabs
    "yeni sekme aç": ("hotkey", (["ctrl", "t"], "Yeni sekme aç", False)),
    "yeni sekme ac": ("hotkey", (["ctrl", "t"], "Yeni sekme aç", False)),
    "yeni sekme": ("hotkey", (["ctrl", "t"], "Yeni sekme aç", False)),
    "sekmeyi kapat": ("hotkey", (["ctrl", "w"], "Sekmeyi kapat", False)),
    "son sekmeyi geri aç": ("hotkey", (["ctrl", "shift", "t"], "Son sekmeyi geri aç", False)),
    "son sekmeyi geri ac": ("hotkey", (["ctrl", "shift", "t"], "Son sekmeyi geri aç", False)),
    "sayfayı yenile": ("hotkey", (["ctrl", "r"], "Sayfayı yenile", False)),
    "sayfayi yenile": ("hotkey", (["ctrl", "r"], "Sayfayı yenile", False)),
    "yenile": ("press", ("f5", "Yenile")),
    # Clipboard & editing
    "geri al": ("hotkey", (["ctrl", "z"], "Geri al", False)),
    "ileri al": ("hotkey", (["ctrl", "y"], "İleri al", False)),
    "yinele": ("hotkey", (["ctrl", "y"], "İleri al", False)),
    "kopyala": ("hotkey", (["ctrl", "c"], "Kopyala", False)),
    "yapıştır": ("hotkey", (["ctrl", "v"], "Yapıştır", False)),
    "yapistir": ("hotkey", (["ctrl", "v"], "Yapıştır", False)),
    "kes": ("hotkey", (["ctrl", "x"], "Kes", False)),
    "tümünü seç": ("hotkey", (["ctrl", "a"], "Tümünü seç", False)),
    "tumunu sec": ("hotkey", (["ctrl", "a"], "Tümünü seç", False)),
    "kaydet": ("hotkey", (["ctrl", "s"], "Kaydet", False)),
    # Scrolling & navigation
    "aşağı kaydır": ("scroll", (-6, "Aşağı kaydır")),
    "asagi kaydir": ("scroll", (-6, "Aşağı kaydır")),
    "yukarı kaydır": ("scroll", (6, "Yukarı kaydır")),
    "yukari kaydir": ("scroll", (6, "Yukarı kaydır")),
    "en üste çık": ("hotkey", (["ctrl", "home"], "En üste çık", False)),
    "en uste cik": ("hotkey", (["ctrl", "home"], "En üste çık", False)),
    "en alta in": ("hotkey", (["ctrl", "end"], "En alta in", False)),
    # Window & capture
    "tam ekran yap": ("press", ("f11", "Tam ekran")),
    "tam ekran": ("press", ("f11", "Tam ekran")),
    "pencereyi küçült": ("hotkey", (["win", "down"], "Pencereyi küçült", False)),
    "pencereyi kucult": ("hotkey", (["win", "down"], "Pencereyi küçült", False)),
    "ekran görüntüsü al": ("hotkey", (["win", "shift", "s"], "Ekran görüntüsü aracı", False)),
    "ekran goruntusu al": ("hotkey", (["win", "shift", "s"], "Ekran görüntüsü aracı", False)),
    # Sensitive action -> requires confirmation
    "ekranı kilitle": ("hotkey", (["win", "l"], "Ekranı kilitle", True)),
    "ekrani kilitle": ("hotkey", (["win", "l"], "Ekranı kilitle", True)),
}

# Remove harmless polite suffixes before exact lookup
_POLITE_SUFFIXES: tuple[str, ...] = (" lütfen", " lutfen", " hemen", " şimdi", " simdi")


class TurkishFastRouter:
    """Matches standalone Turkish commands directly to desktop actions in <1ms."""

    @staticmethod
    def match_fast_command(text: str) -> Optional[list[DesktopAction]]:
        if not text or not text.strip():
            return None

        norm = tr_lower(text)
        if not norm:
            return None

        # Pad with spaces to detect compound words cleanly
        padded = f" {norm} "
        if any(marker in padded for marker in _COMPOUND_MARKERS):
            return None

        # Strip polite trailing words
        for suffix in _POLITE_SUFFIXES:
            if norm.endswith(suffix):
                norm = norm[: -len(suffix)].strip()

        if len(norm.split()) > 5:
            return None

        entry = _FAST_COMMANDS.get(norm)
        if not entry:
            return None

        kind, payload = entry
        if kind == "hotkey":
            keys, label, confirm = payload  # type: ignore[misc]
            return _hotkey(list(keys), str(label), bool(confirm))
        if kind == "press":
            key, label = payload  # type: ignore[misc]
            return _press(str(key), str(label))
        if kind == "scroll":
            dy, label = payload  # type: ignore[misc]
            return _scroll(int(dy), str(label))
        if kind == "run":
            cmd, label = payload  # type: ignore[misc]
            return _win_run(str(cmd), str(label))
        return None
