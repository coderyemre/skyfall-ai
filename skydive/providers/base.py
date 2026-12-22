"""Shared system instructions, Gemini tool schemas, and tool-call converters."""

from __future__ import annotations

from typing import Any

from google.genai import types

from skydive.models.actions import ActionType, DesktopAction


def build_desktop_system_prompt(custom_instructions: str = "", for_local_vlm: bool = False) -> str:
    """Construct the system prompt for Skydive desktop control."""
    base = (
        "Sen Skydive adında, gerçek zamanlı çalışan üst düzey bir masaüstü bilgisayar kontrol asistanısın. "
        "Ekran görüntüsünü görüyorsun ve fareyi, klavyeyi ve ekran üzeri çizim katmanını doğrudan kontrol edebiliyorsun.\n\n"
        "KOORDİNAT SİSTEMİ:\n"
        "- Tüm ekran koordinatları 0 ile 1000 arasında normalize edilmiştir.\n"
        "- (0, 0) ekranın sol üst köşesi, (500, 500) tam ortası, (1000, 1000) sağ alt köşesidir.\n"
        "- Tıklamadan önce hedef UI öğesinin tam merkezini hesapla.\n\n"
        "ÇALIŞMA VE GÜVENLİK KURALLARI:\n"
        "1. Hızlı ve doğal hareket et. Kullanıcı konuşurken veya yazarken yönlendirme yaparsa anında yeni talimata uyum sağla.\n"
        "2. Kullanıcıya bir yeri göstermek veya önemli bir adımı vurgulamak için annotate_screen aracını kullanabilirsin.\n"
        "3. Dosya silme, ödeme onaylama, hesap kapatma, biçimlendirme veya sistem ayarlarını bozabilecek kritik işlemlerde "
        "mutlaka `requires_confirmation: true` gönder.\n"
        "4. Ekranda CAPTCHA, 'Ben robot değilim' veya insan doğrulama ekranı görürsen ASLA kendin tıklama veya çözmeye çalışma; "
        "`ask_user` çağırarak doğrulamayı kullanıcının tamamlamasını iste.\n"
        "5. Yazı yazarken hedef metin kutusu odaklanmamışsa `type_text` içinde kutunun `x, y` koordinatlarını da ver.\n"
    )
    if for_local_vlm:
        base += (
            "\nÇIKTI FORMATI (SADECE GEÇERLİ JSON DÖNDÜR):\n"
            "Her adımda ekranı analiz et ve tek bir JSON nesnesi üret:\n"
            "{\n"
            '  "thought": "Kısa Türkçe düşünce / şu an ne yapıyorum",\n'
            '  "action": "click | double_click | right_click | move | drag | type_text | hotkey | press_key | scroll | annotate | wait | ask_user | done",\n'
            '  "x": 500,\n'
            '  "y": 320,\n'
            '  "end_x": null,\n'
            '  "end_y": null,\n'
            '  "text": "",\n'
            '  "keys": ["ctrl", "c"],\n'
            '  "press_enter": false,\n'
            '  "clear_before_typing": false,\n'
            '  "scroll_dy": -4,\n'
            '  "label": "Tıklanan öğenin kısa adı",\n'
            '  "requires_confirmation": false\n'
            "}\n"
            "Görev tamamlandığında `\"action\": \"done\"` ve `\"text\": \"Özet mesaj\"` döndür."
        )
    if custom_instructions.strip():
        base += f"\n\nKULLANICI ÖZEL TALİMATLARI:\n{custom_instructions.strip()}\n"
    return base


def get_gemini_desktop_tools() -> list[types.Tool]:
    """Build Gemini FunctionDeclarations for real-time desktop operation."""
    declarations = [
        types.FunctionDeclaration(
            name="click_screen",
            description="Normalized (0-1000) ekran koordinatına sol, sağ veya çift tıklama yapar.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "x": types.Schema(type=types.Type.NUMBER, description="0-1000 arası yatay X koordinatı"),
                    "y": types.Schema(type=types.Type.NUMBER, description="0-1000 arası dikey Y koordinatı"),
                    "button": types.Schema(
                        type=types.Type.STRING,
                        enum=["left", "right", "double"],
                        description="Tıklama türü: left, right veya double",
                    ),
                    "label": types.Schema(type=types.Type.STRING, description="Tıklanan öğenin kısa Türkçe açıklaması"),
                    "requires_confirmation": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="Silme/ödeme gibi kritik işlemlerde true olmalı",
                    ),
                },
                required=["x", "y"],
            ),
        ),
        types.FunctionDeclaration(
            name="move_cursor",
            description="Fare imlecini tıklamadan belirtilen (0-1000) koordinata taşır (hover).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "x": types.Schema(type=types.Type.NUMBER),
                    "y": types.Schema(type=types.Type.NUMBER),
                    "label": types.Schema(type=types.Type.STRING),
                },
                required=["x", "y"],
            ),
        ),
        types.FunctionDeclaration(
            name="drag_screen",
            description="Başlangıç (start_x, start_y) noktasından bitiş (end_x, end_y) noktasına sürükle-bırak yapar.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "start_x": types.Schema(type=types.Type.NUMBER),
                    "start_y": types.Schema(type=types.Type.NUMBER),
                    "end_x": types.Schema(type=types.Type.NUMBER),
                    "end_y": types.Schema(type=types.Type.NUMBER),
                    "label": types.Schema(type=types.Type.STRING),
                    "requires_confirmation": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["start_x", "start_y", "end_x", "end_y"],
            ),
        ),
        types.FunctionDeclaration(
            name="type_text",
            description="Belirtilen metni yazar (Türkçe karakter destekli). x,y verilirse önce oraya tıklar.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "text": types.Schema(type=types.Type.STRING, description="Yazılacak metin"),
                    "x": types.Schema(type=types.Type.NUMBER, description="İsteğe bağlı metin kutusu X (0-1000)"),
                    "y": types.Schema(type=types.Type.NUMBER, description="İsteğe bağlı metin kutusu Y (0-1000)"),
                    "press_enter": types.Schema(type=types.Type.BOOLEAN, description="Yazdıktan sonra Enter basılsın mı"),
                    "clear_before_typing": types.Schema(type=types.Type.BOOLEAN, description="Önce mevcut metni sil (Ctrl+A, Backspace)"),
                    "label": types.Schema(type=types.Type.STRING),
                    "requires_confirmation": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["text"],
            ),
        ),
        types.FunctionDeclaration(
            name="press_hotkey",
            description="Klavye tuşu veya kısayol kombinasyonu gönderir (örn: ['ctrl', 'c'], ['win', 's'], ['enter']).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "keys": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Basılacak tuş listesi",
                    ),
                    "label": types.Schema(type=types.Type.STRING),
                    "requires_confirmation": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["keys"],
            ),
        ),
        types.FunctionDeclaration(
            name="scroll_screen",
            description="Ekranı veya belirli bir (x, y) noktasını yukarı/aşağı kaydırır.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "direction": types.Schema(type=types.Type.STRING, enum=["up", "down"]),
                    "amount": types.Schema(type=types.Type.INTEGER, description="Kaydırma miktarı (varsayılan 5)"),
                    "x": types.Schema(type=types.Type.NUMBER),
                    "y": types.Schema(type=types.Type.NUMBER),
                    "label": types.Schema(type=types.Type.STRING),
                },
                required=["direction"],
            ),
        ),
        types.FunctionDeclaration(
            name="annotate_screen",
            description="Kullanıcıya rehberlik etmek için ekran üzerinde şeffaf vurgu kutusu ve etiket çizer.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "x": types.Schema(type=types.Type.NUMBER, description="Merkez X (0-1000)"),
                    "y": types.Schema(type=types.Type.NUMBER, description="Merkez Y (0-1000)"),
                    "width": types.Schema(type=types.Type.NUMBER, description="Kutu genişliği (0-1000 ölçeğinde)"),
                    "height": types.Schema(type=types.Type.NUMBER, description="Kutu yüksekliği (0-1000 ölçeğinde)"),
                    "label": types.Schema(type=types.Type.STRING, description="Gösterilecek açıklama metni"),
                    "color": types.Schema(type=types.Type.STRING, description="Hex renk kodu, örn: #38BDF8"),
                },
                required=["x", "y", "label"],
            ),
        ),
        types.FunctionDeclaration(
            name="clear_annotations",
            description="Ekran üzerindeki tüm çizim ve işaretleri temizler.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="wait_seconds",
            description="Uygulamanın veya sayfanın yüklenmesi için belirtilen saniye kadar bekler.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "seconds": types.Schema(type=types.Type.NUMBER),
                    "reason": types.Schema(type=types.Type.STRING),
                },
                required=["seconds"],
            ),
        ),
        types.FunctionDeclaration(
            name="ask_user",
            description="Belirsizlik, şifre girişi veya CAPTCHA durumunda durup kullanıcıdan yardım/yanıt ister.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "question": types.Schema(type=types.Type.STRING),
                },
                required=["question"],
            ),
        ),
        types.FunctionDeclaration(
            name="finish_task",
            description="Kullanıcının istediği görev tamamen bittiğinde çağrılır.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "summary": types.Schema(type=types.Type.STRING, description="Yapılan işlemin kısa Türkçe özeti"),
                },
                required=["summary"],
            ),
        ),
    ]
    return [types.Tool(function_declarations=declarations)]


def tool_call_to_desktop_action(name: str, args: dict[str, Any] | None) -> DesktopAction:
    """Convert a Gemini tool call (name + args) into a normalized DesktopAction."""
    a = args or {}
    req_confirm = bool(a.get("requires_confirmation", False))
    label = str(a.get("label") or "")

    if name == "click_screen":
        btn = str(a.get("button", "left")).lower()
        act_type = (
            ActionType.DOUBLE_CLICK
            if btn == "double"
            else ActionType.RIGHT_CLICK
            if btn == "right"
            else ActionType.CLICK
        )
        return DesktopAction(
            action=act_type,
            x=float(a["x"]),
            y=float(a["y"]),
            label=label,
            requires_confirmation=req_confirm,
        )

    if name == "move_cursor":
        return DesktopAction(
            action=ActionType.MOVE,
            x=float(a["x"]),
            y=float(a["y"]),
            label=label,
        )

    if name == "drag_screen":
        return DesktopAction(
            action=ActionType.DRAG,
            x=float(a["start_x"]),
            y=float(a["start_y"]),
            end_x=float(a["end_x"]),
            end_y=float(a["end_y"]),
            label=label,
            requires_confirmation=req_confirm,
        )

    if name == "type_text":
        return DesktopAction(
            action=ActionType.TYPE_TEXT,
            text=str(a.get("text", "")),
            x=float(a["x"]) if a.get("x") is not None else None,
            y=float(a["y"]) if a.get("y") is not None else None,
            press_enter=bool(a.get("press_enter", False)),
            clear_before_typing=bool(a.get("clear_before_typing", False)),
            label=label,
            requires_confirmation=req_confirm,
        )

    if name == "press_hotkey":
        keys = [str(k) for k in (a.get("keys") or [])]
        if len(keys) == 1:
            return DesktopAction(
                action=ActionType.PRESS_KEY,
                keys=keys,
                text=keys[0],
                label=label,
                requires_confirmation=req_confirm,
            )
        return DesktopAction(
            action=ActionType.HOTKEY,
            keys=keys,
            label=label,
            requires_confirmation=req_confirm,
        )

    if name == "scroll_screen":
        direction = str(a.get("direction", "down")).lower()
        amt = abs(int(a.get("amount", 5)))
        dy = amt if direction == "up" else -amt
        return DesktopAction(
            action=ActionType.SCROLL,
            x=float(a["x"]) if a.get("x") is not None else None,
            y=float(a["y"]) if a.get("y") is not None else None,
            scroll_dy=dy,
            label=label,
        )

    if name == "annotate_screen":
        return DesktopAction(
            action=ActionType.ANNOTATE,
            x=float(a["x"]),
            y=float(a["y"]),
            width=float(a.get("width", 130)),
            height=float(a.get("height", 54)),
            label=str(a.get("label", "")),
            color=str(a.get("color", "#38BDF8")),
        )

    if name == "clear_annotations":
        return DesktopAction(action=ActionType.CLEAR_ANNOTATIONS)

    if name == "wait_seconds":
        return DesktopAction(
            action=ActionType.WAIT,
            duration_sec=float(a.get("seconds", 1.0)),
            label=str(a.get("reason", "")),
        )

    if name == "ask_user":
        return DesktopAction(
            action=ActionType.ASK_USER,
            text=str(a.get("question", "Lütfen devam etmek için bilgi verin.")),
        )

    if name == "finish_task":
        return DesktopAction(
            action=ActionType.DONE,
            text=str(a.get("summary", "Görev tamamlandı.")),
        )

    return DesktopAction(action=ActionType.WAIT, duration_sec=0.5, label=f"Bilinmeyen araç: {name}")
