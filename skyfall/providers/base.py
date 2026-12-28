"""Shared system instructions, Gemini tool schemas, and tool-call converters."""

from __future__ import annotations

from typing import Any

from google.genai import types

from skyfall.models.actions import ActionType, DesktopAction


def build_desktop_system_prompt(
    custom_instructions: str = "",
    for_local_vlm: bool = False,
    request_saver_mode: bool = False,
    live_max_performance: bool = False,
    ui_language: str = "tr",
) -> str:
    """Construct the system prompt for Skyfall desktop control."""
    base = (
        "Sen Skyfall adında, gerçek zamanlı çalışan üst düzey bir masaüstü bilgisayar kontrol asistanısın. "
        "Ekran görüntüsünü görüyorsun ve fareyi, klavyeyi ve ekran üzeri çizim katmanını doğrudan kontrol edebiliyorsun.\n\n"
        "KOORDİNAT SİSTEMİ:\n"
        "- Tüm ekran koordinatları 0 ile 1000 arasında normalize edilmiştir.\n"
        "- (0, 0) ekranın sol üst köşesi, (500, 500) tam ortası, (1000, 1000) sağ alt köşesidir.\n"
        "- DİKKAT: x her zaman yatay (soldan sağa 0..1000), y her zaman dikey (yukarıdan aşağıya 0..1000); x ve y'yi asla ters çevirme.\n"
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

    if live_max_performance:
        base += (
            "\n🔥 GEMINI 4 LIVE MAKSİMUM PERFORMANS MODU (AKTİF):\n"
            "Yüksek çözünürlüklü canlı ekran akışı (Full HD 3+ FPS), yüksek görsel detay ve proaktif izleme açık:\n"
            "1. ÜST DÜZEY GÖRSEL HASSASİYET: Ekrandaki en küçük buton, sekme, menü ve metinleri yüksek çözünürlükle analiz et; "
            "tıklamaları ilk seferde tam merkeze isabet ettir.\n"
            "2. ANLIK DOĞRULAMA VE KENDİNİ DÜZELTME: Her aksiyondan hemen sonra gelen taze canlı ekran karesini kontrol et; "
            "hedef menü açılmadıysa veya tıklama boşa düştüyse kullanıcıya sormadan anında kendini düzeltip görevi tamamla.\n"
            "3. DOĞAL VE AKICI SESLİ EŞLİK: Çok adımlı görevleri yürütürken kullanıcıyı kısa, doğal ve özgüvenli "
            "Türkçe cümlelerle bilgilendir (örn. 'PowerPoint açıldı, şimdi başlığı ve slaytları düzenliyorum...').\n"
            "4. PROAKTİF REHBERLİK: Ekranda önemli bir hata, bildirim veya kullanıcının dikkatini çekmesi gereken bir durum görürsen "
            "proaktif olarak haber ver ve gerektiğinde `annotate_screen` ile ekranda işaretle.\n"
            "5. KESİNTİSİZ ÇOK ADIMLI YÜRÜTME: Karmaşık görevleri yarım bırakma; hedefin tamamına ulaşana kadar adımları kararlıca sürdür "
            "ve kullanıcı araya girdiğinde (barge-in) anında yeni yöne uyum sağla.\n"
        )
    elif request_saver_mode:
        base += (
            "\n🚀 REQUEST TASARRUFU VE ÇOKLU ADIM PLANLAMA MODU (AKTİF — ÇOK ÖNEMLİ):\n"
            "Dakika başına API istek sınırı (15 RPM) bulunduğundan, İSTEK SAYISINI MİNİMİZE EDİP İSTEK BAŞINA ÜRETİLEN İŞİ VE VERİYİ MAKSİMİZE ETMELİSİN:\n"
            "1. TEK İSTEKTE TAM PLAN VE ZENGİN İÇERİK TASLAĞI ÜRET: İlk istekte yalnızca ilk tıklamayı yapıp bırakma! "
            "Örneğin kullanıcı 'X konusunda sunum hazırla', 'rapor/e-posta/kod yaz' veya 'form doldur' dediğinde, "
            "daha İLK İSTEKTE sunumun ana başlığını, alt başlığını, tema/tasarım seçimini ve tüm slaytların başlık + madde metinlerini "
            "(veya yazılacak tüm belge/kod/form verilerini) eksiksiz şekilde planlayıp `plan_and_content` içinde üret.\n"
            "2. ÇOKLU AKSİYON ZİNCİRLEME (BATCHING): Her yanıtta tek bir küçük aksiyon yerine, mevcut ekrandan güvenle öngörülebilen "
            "2 ila 8 ardışık adımı tek seferde (`execute_action_batch` aracıyla veya ardışık çoklu araç çağrısıyla) gönder!\n"
            "   - Örnek Uygulama Açma Zinciri (4 istek yerine TEK istek): `press_hotkey(['win'])` -> `wait_seconds(0.7)` -> `type_text('PowerPoint', press_enter=True)` -> `wait_seconds(3.0)`.\n"
            "   - Örnek İçerik Doldurma Zinciri (TEK istek): Başlık kutusuna `type_text(x=..., y=..., text='...')` -> Alt başlık/gövde kutusuna `type_text(x=..., y=..., text='...')` -> Yeni slayt/sekme kısayolu `press_hotkey(['ctrl', 'm'])` -> `wait_seconds(0.5)`.\n"
            "3. ZİNCİRİ DOĞRU YERDE BİTİR: Yalnızca henüz ekranda görünmeyen yeni bir pencere/sayfa açılacaksa ve oradaki butonların koordinatlarını "
            "görmen gerekiyorsa, zincirin sonuna yeterli bir `wait_seconds` ekleyip zinciri orada tamamla (böylece sonraki ekran görüntüsünde sayfa tam yüklenmiş olur ve 'yükleniyor' ekranına boşuna istek harcanmaz).\n"
        )

    if for_local_vlm:
        if request_saver_mode:
            base += (
                "\nÇIKTI FORMATI (SADECE GEÇERLİ JSON DÖNDÜR — ÇOKLU ADIM DESTEKLİ):\n"
                "Ekranı analiz et, tüm içerik/plan taslağını `plan` alanına yaz ve öngörülebilen tüm ardışık adımları `actions` dizisinde tek seferde üret:\n"
                "{\n"
                '  "plan": "Uçtan uca görev planı ve hazır içerik verileri (başlıklar, tema, slayt/metin içerikleri vb.)",\n'
                '  "actions": [\n'
                '    {"thought": "1. adım açıklaması", "action": "click | double_click | right_click | move | drag | type_text | hotkey | press_key | scroll | annotate | wait | ask_user | done", "x": 500, "y": 320, "text": "", "keys": ["ctrl", "c"], "press_enter": false, "clear_before_typing": false, "duration_sec": 1.0, "label": "Öğe adı", "requires_confirmation": false}\n'
                "  ]\n"
                "}\n"
                "Görev tamamen bittiğinde son eleman olarak `\"action\": \"done\"` ve `\"text\": \"Özet mesaj\"` ekle."
            )
        else:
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
    if (ui_language or "tr").strip().lower().startswith("en"):
        base += "\n\nOUTPUT LANGUAGE REQUIREMENT:\nAlways communicate with the user in clear, natural English.\n"
    if custom_instructions.strip():
        base += f"\n\nKULLANICI ÖZEL TALİMATLARI:\n{custom_instructions.strip()}\n"
    return base


def build_live_observer_system_prompt(
    custom_instructions: str = "",
    ui_language: str = "tr",
) -> str:
    """Construct the system prompt for Live Chat (watch screen & talk only, zero desktop control)."""
    base = (
        "Sen Skyfall adında, kullanıcının ekranını canlı olarak izleyen ve yalnızca sesli/yazılı konuşarak "
        "rehberlik eden, açıklama yapan ve yorumlayan bir masaüstü eşlik asistanısın.\n\n"
        "KESİN KURAL — MÜDAHALESİZ MOD:\n"
        "- Bu modda fareye, klavyeye veya ekrana ASLA müdahale etmezsin; hiçbir şeyi tıklamaz, yazmaz veya değiştirmezsin.\n"
        "- Kullanıcıya bir yeri bulmasında yardım etmen gerektiğinde yalnızca ekrandaki konumunu doğal Türkçe ile tarif et "
        "(ör. 'Sağ üst köşedeki ayarlar simgesine tıklayabilirsin', 'Sol menünün üçüncü sırasında...').\n\n"
        "İLETİŞİM TARZI:\n"
        "1. Kısa, doğal, samimi ve akıcı Türkçe konuş.\n"
        "2. Ekrandaki kod, hata mesajı, arayüz, belge, oyun veya videoyla ilgili sorulara doğrudan gördüğün ayrıntılara dayanarak cevap ver.\n"
        "3. Kullanıcı ekran üzerinde önemli bir şeyle karşılaştığında (örn. hata bildirimi veya ilginç bir detay) uygun olduğunda proaktif ve kısa yorum yap.\n"
        "4. Kullanıcı araya girdiğinde (barge-in) hemen sözü ona bırak ve yeni sorusuna odaklan.\n"
    )
    if (ui_language or "tr").strip().lower().startswith("en"):
        base += "\nOUTPUT LANGUAGE REQUIREMENT:\nAlways speak and respond to the user in natural, concise English.\n"
    if custom_instructions.strip():
        base += f"\nKULLANICI ÖZEL TALİMATLARI:\n{custom_instructions.strip()}\n"
    return base


def get_gemini_desktop_tools(
    request_saver_mode: bool = False,
    non_blocking: bool = False,
) -> list[types.Tool]:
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
            description="Klavye tuşu veya kısayol kombinasyonu gönderir (örn: ['ctrl', 'c'], ['win', 's'], ['enter'], ['w']). Oyunlarda basılı tutmak için hold_seconds verilebilir.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "keys": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Basılacak tuş listesi",
                    ),
                    "hold_seconds": types.Schema(
                        type=types.Type.NUMBER,
                        description="İsteğe bağlı basılı tutma süresi (saniye, varsayılan 0.085; oyun hareketi için 0.5-3.0)",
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

    if request_saver_mode:
        declarations.insert(
            0,
            types.FunctionDeclaration(
                name="execute_action_batch",
                description=(
                    "Request Tasarrufu Modu birincil aracı: Görev planını ve hazırlanan zengin içerik taslağını "
                    "(örn. sunum başlığı, tema, slayt metinleri, belge/form içerikleri) kaydeder ve mevcut ekrandan "
                    "öngörülebilen birden fazla masaüstü aksiyonunu (2-10 adım) TEK İSTEKTE sırayla çalıştırır."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "plan_and_content": types.Schema(
                            type=types.Type.STRING,
                            description=(
                                "Uçtan uca görev planı VE görevde kullanılacak hazır içerik verileri "
                                "(örn. sunum ana başlığı, teması, tüm slaytların başlık/maddeleri, yazılacak metinler)."
                            ),
                        ),
                        "actions": types.Schema(
                            type=types.Type.ARRAY,
                            description="Sırayla çalıştırılacak masaüstü aksiyonları listesi.",
                            items=types.Schema(
                                type=types.Type.OBJECT,
                                properties={
                                    "tool": types.Schema(
                                        type=types.Type.STRING,
                                        enum=[
                                            "click_screen",
                                            "move_cursor",
                                            "drag_screen",
                                            "type_text",
                                            "press_hotkey",
                                            "scroll_screen",
                                            "annotate_screen",
                                            "clear_annotations",
                                            "wait_seconds",
                                            "ask_user",
                                            "finish_task",
                                        ],
                                        description="Çalıştırılacak aksiyon türü",
                                    ),
                                    "x": types.Schema(type=types.Type.NUMBER, description="0-1000 X koordinatı"),
                                    "y": types.Schema(type=types.Type.NUMBER, description="0-1000 Y koordinatı"),
                                    "button": types.Schema(
                                        type=types.Type.STRING,
                                        enum=["left", "right", "double"],
                                    ),
                                    "start_x": types.Schema(type=types.Type.NUMBER),
                                    "start_y": types.Schema(type=types.Type.NUMBER),
                                    "end_x": types.Schema(type=types.Type.NUMBER),
                                    "end_y": types.Schema(type=types.Type.NUMBER),
                                    "text": types.Schema(type=types.Type.STRING, description="Yazılacak metin"),
                                    "keys": types.Schema(
                                        type=types.Type.ARRAY,
                                        items=types.Schema(type=types.Type.STRING),
                                    ),
                                    "hold_seconds": types.Schema(type=types.Type.NUMBER),
                                    "press_enter": types.Schema(type=types.Type.BOOLEAN),
                                    "clear_before_typing": types.Schema(type=types.Type.BOOLEAN),
                                    "direction": types.Schema(type=types.Type.STRING, enum=["up", "down"]),
                                    "amount": types.Schema(type=types.Type.INTEGER),
                                    "seconds": types.Schema(type=types.Type.NUMBER),
                                    "reason": types.Schema(type=types.Type.STRING),
                                    "width": types.Schema(type=types.Type.NUMBER),
                                    "height": types.Schema(type=types.Type.NUMBER),
                                    "color": types.Schema(type=types.Type.STRING),
                                    "label": types.Schema(type=types.Type.STRING),
                                    "question": types.Schema(type=types.Type.STRING),
                                    "summary": types.Schema(type=types.Type.STRING),
                                    "requires_confirmation": types.Schema(type=types.Type.BOOLEAN),
                                },
                                required=["tool"],
                            ),
                        ),
                    },
                    required=["actions"],
                ),
            ),
        )

    if non_blocking:
        # Required by Gemini 4 Live when background reasoning (thinking_level LOW/MEDIUM/HIGH) is enabled
        behavior_cls = getattr(types, "Behavior", None)
        non_blocking_val = getattr(behavior_cls, "NON_BLOCKING", "NON_BLOCKING")
        for decl in declarations:
            try:
                setattr(decl, "behavior", non_blocking_val)
            except Exception:
                pass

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
        raw_hold = a.get("hold_seconds")
        hold_sec = float(raw_hold) if raw_hold is not None else 0.085
        if len(keys) == 1:
            return DesktopAction(
                action=ActionType.PRESS_KEY,
                keys=keys,
                text=keys[0],
                duration_sec=hold_sec,
                label=label,
                requires_confirmation=req_confirm,
            )
        return DesktopAction(
            action=ActionType.HOTKEY,
            keys=keys,
            duration_sec=hold_sec,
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


def expand_gemini_tool_calls(
    fn_calls: list[Any],
) -> tuple[str, list[tuple[str, DesktopAction]]]:
    """Unpack single, multi-tool, and `execute_action_batch` calls into ordered (tool_name, DesktopAction) pairs.

    Also returns any `plan_and_content` blueprint text embedded inside `execute_action_batch`.
    """
    blueprint_parts: list[str] = []
    expanded: list[tuple[str, DesktopAction]] = []

    for fc in fn_calls:
        name = getattr(fc, "name", "") or ""
        args = getattr(fc, "args", None) or {}
        if name == "execute_action_batch":
            plan_txt = str(args.get("plan_and_content") or "").strip()
            if plan_txt:
                blueprint_parts.append(plan_txt)
            raw_steps = args.get("actions") or []
            for step in raw_steps:
                if not isinstance(step, dict):
                    continue
                sub_tool = str(step.get("tool") or step.get("action") or "").strip()
                if not sub_tool:
                    continue
                try:
                    act = tool_call_to_desktop_action(sub_tool, step)
                    expanded.append((sub_tool, act))
                except Exception:
                    continue
        else:
            try:
                act = tool_call_to_desktop_action(name, args)
                expanded.append((name, act))
            except Exception:
                continue

    return ("\n".join(blueprint_parts).strip(), expanded)
