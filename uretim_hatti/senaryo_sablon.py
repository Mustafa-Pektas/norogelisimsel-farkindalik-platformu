"""Senaryo şablonu: video tanımından (kartlar + profil + karakterler) HappyWan promptları ve kalite kontrol tanımı üretir.
    python senaryo_sablon.py TANIM.json CIKIS_KLASORU
TANIM.json örneği:
    {"kimlik": "v001", "baslangic_gorseli": "gorsel.jpeg", "cocuk_adi": "Deniz",
     "cocuk": "toddler girl", "zamir": "she", "yetiskin": "father", "yetiskin_rol": "baba",
     "ses_tarifi": "a soft, warm, medium-low male voice speaking Turkish",
     "hedef_oyuncak": "the red ball on the white shelf behind them",
     "kartlar": [["D01", "tipik"], ["D02", "tipik"], ["D06", "atipik"], ...]}       # ya da
     "parcalar": [[["D01","tipik"],["D02","tipik"],["D06","atipik"]], [...], [...]]  # parça düzeni elle
Yapı (kullanıcı kararı 2026-12-12, hocanın istediği biçim): her video SABİT 3 × 45 sn = 135 sn; parça başına en çok
3 uyaran; artan süre olaylar arası boşluklara eşit dağıtılır (en az 4–5 sn). 'kartlar' verilirse malzemeye göre
gruplanır: parça 1 nesnesiz sosyal (D01, D02, D06), parça 2 küplerle (D05, D09, D07), parça 3 boyayla (D10, D08 + boş yer).
Kurallar (HappyWan denemelerinden, 2026-12-10/11):
- Parça 1 ve 2, 7 sn durgun kapanışla biter; sonraki parça aynı pozla başlar (son kareden başlatılır).
- İsim/cümleler tırnaksız ve iki noktasız; ekranda yazı/altyazı açıkça yasak; kamera sabit.
- Yetişkinin elleri ve çocuğun yüzü 'aksi söylenmedikçe' nötr tarif edilir (istenmeyen gülümseme/el uzatma çıkıyordu).
- Konuşmalı uyaranda 'yalnızca bir kez söyler, tekrarlamaz' (90 sn videoda yönerge iki kez söylenmişti).
- Klinik terim yasak (autis|atypical|delay|diagnos).
Etiketler senaryodan DEĞİL, kalite kontrolün ölçtüğü gerçekleşen zamanlardan üretilmelidir."""
import json
import os
import re
import sys

PARCA_S = 45
PARCA_SAYISI = 3
PARCA_UYARAN_MAX = 3
TABAN_S = 5            # 1. parça başı sakin oyun
ACILIS_S = 4           # 2. ve 3. parça başı durgun bölüm
KAPANIS_S = 2          # parça 1 ve 2 sonu sakinleşme (ek yeri); yalnız son kare önemli (kullanıcı kararı 2026-12-12)
# Olaylar arasında ve son olaydan sonra çocuğun KENDİ BAŞINA doğal oyunu (kullanıcı: "NPC gibi önlerine bakıyorlar").
# Kartlarla karışmasın: yetişkine bakmaz/göstermez (D01/D05/D07), kâğıda ve boyaya dokunmaz (D10).
OYUNLAR = [
    "stacks two or three cubes on top of each other and then gently knocks them over",
    "lines the cubes up in a row on the rug, one after another",
    "slides one cube slowly back and forth on the rug",
    "picks up a cube, turns it over in {P2} hands and puts it back in a different place",
    "sorts the cubes by colour, moving them into small groups in front of {P3}",
    "rolls a cube slowly between both hands and then sets it down next to the others",
]
OYUN_KURALI = ("during this free play, and only outside the events described above, the {C} does not look at the {A}, "
               "does not hold anything up toward the {A}, and does not touch the paper or the crayon; the {A} watches "
               "quietly without smiling, pointing, clapping or speaking.")
# Durgun kapanış pozları: her parçada farklı ve doğal, ama az hareketli (ek yeri için). Kullanıcı: her seferinde aynı
# şekilde durmaları göze batar. Seçim kimlik+parça numarasına göre (tekrar üretilebilir). {C},{P2},{P3},{A},{A2} doldurulur.
KAPANIS_POZLARI = [
    "the {C} quietly holds one toy in {P2} lap and looks down at it, moving very little; the {A} watches {P3} with a "
    "relaxed, neutral face, hands resting loosely on {A2} knees.",
    "the {C} sits calmly and gazes toward the window for a moment, hands resting on the rug; the {A} sits still and "
    "looks softly at {P3}.",
    "the {C} leans forward a little with both hands resting on the rug near the toys, looking at them without picking "
    "anything up; the {A} sits with {A2} hands loosely clasped in {A2} lap.",
    "the {C} sits back and rests {P2} hands in {P2} lap, looking at the toys in front of {P3}; the {A} glances down at "
    "the rug and then back at the {C}, otherwise still.",
    "the {C} slowly turns one toy in {P2} hands, almost still, looking at it; the {A} sits quietly with a calm face, "
    "one hand resting on {A2} knee.",
    "the {C} sits still and watches {P2} own hands resting on the rug; the {A} leans back slightly and sits quietly.",
]
SON_KAPANIS_S = 3      # parça 3 sonu (en az)
BOSLUK_S = 5           # olaylar arası en az boşluk (tanımda "bosluk_s": 4–5)
BOSLUK_MAX_S = 9       # olaylar arası en çok boşluk (tepki penceresi; çocuk oynamaya devam eder). Asıl israf parça
                       # sonundaki donuk bölümdü → kapanış 4 sn + birleştirmede kırpma (2026-12-12)
GRUP = {"D01": 0, "D02": 0, "D06": 0, "D05": 1, "D09": 1, "D07": 1, "D10": 2, "D08": 2}
YASAK = re.compile(r"autis|atypical|delay|diagnos", re.I)

# Kart kütüphanesi: (süre_sn, yetişkinin Türkçe sözü veya None, prompt cümlesi). {C}=çocuk, {P}=zamir, {A}=yetişkin,
# {N}=çocuk adı, {T}=hedef oyuncak. 'denendi' = HappyWan'da üretilip analizde doğrulandı.
KARTLAR = {
    ("D01", "tipik"): dict(sure=6, soz="{N}", denendi=True, metin=(
        "the {A} says in Turkish the single word {N}, once. Within about one second the {C} turns {P2} head and looks at "
        "the {A}'s face for about two seconds, then looks back down at what {P} was playing with.")),
    ("D01", "atipik"): dict(sure=6, soz="{N}", denendi=True, metin=(
        "the {A} says in Turkish the single word {N}, once. The {C} keeps looking down at what {P} is playing with and "
        "does not turn {P2} head or look at the {A}.")),
    ("D02", "tipik"): dict(sure=8, soz="Bak", denendi=True, metin=(
        "the {A} says in Turkish the single word Bak, once, and at the same time extends {A2} arm and points at {T}. "
        "The {C} turns {P2} head and looks at {T} for about two seconds. The {A} lowers {A2} arm back to {A2} lap.")),
    ("D02", "atipik"): dict(sure=8, soz="Bak", denendi=True, metin=(
        "the {A} says in Turkish the single word Bak, once, and at the same time extends {A2} arm and points at {T}. "
        "The {C} keeps looking down at what {P} is playing with and does not look where the {A} points. "
        "The {A} lowers {A2} arm back to {A2} lap.")),
    ("D05", "tipik"): dict(sure=7, soz=None, denendi=True, metin=(
        "the {C} picks up one toy, holds it up toward the {A}, looks at the {A}'s face for a moment as if showing it, "
        "then puts it back down.")),
    ("D05", "atipik"): dict(sure=7, soz=None, denendi=True, metin=(
        "the {C} picks up one toy and looks at it closely in {P2} own hands, turning it over, without holding it up "
        "toward the {A} and without looking at the {A}, then puts it back down.")),
    ("D06", "tipik"): dict(sure=7, soz=None, denendi=False, metin=(
        "the {A} looks at the {C} and claps {A2} hands three times, then puts {A2} hands back in {A2} lap. "
        "About one second later the {C} looks at the {A} and claps {P2} own hands two or three times.")),
    ("D06", "atipik"): dict(sure=7, soz=None, denendi=True, metin=(
        "the {A} looks at the {C} and claps {A2} hands three times, then puts {A2} hands back in {A2} lap. "
        "The {C} does not clap and does not copy the {A}; {P} keeps playing.")),
    ("D07", "tipik"): dict(sure=6, soz=None, denendi=True, metin=(
        "the {A} looks at the {C} and gives {P3} a big warm smile without speaking. About one second later the {C} "
        "looks up at the {A}'s face and smiles back clearly, then looks down again.")),
    ("D07", "atipik"): dict(sure=6, soz=None, denendi=True, metin=(
        "the {A} looks at the {C} and gives {P3} a big warm smile without speaking. The {C} does not look up and does "
        "not smile; {P} keeps looking down with a neutral face.")),
    ("D08", "tipik"): dict(sure=8, soz="Kalemi bana ver", denendi=True, metin=(
        "the {A} says in Turkish the short sentence Kalemi bana ver, once, with {A2} hands still resting in {A2} lap "
        "and without pointing or reaching. About two seconds later the {C} holds the crayon out toward the {A}; only "
        "then does the {A} lift one hand and take it.")),
    ("D08", "atipik"): dict(sure=8, soz="Kalemi bana ver", denendi=True, metin=(
        "the {A} says in Turkish the short sentence Kalemi bana ver, once, with {A2} hands staying in {A2} lap; "
        "{A3} does not reach out or point. The {C} does not give the crayon; {P} keeps holding it and keeps scribbling "
        "on the paper without looking at the {A}.")),
    ("D09", "tipik"): dict(sure=8, soz="Blokları kutuya koy", denendi=True, metin=(
        "the {A} says in Turkish the short sentence Blokları kutuya koy, once, without pointing. About one second "
        "later the {C} picks up one cube, moves it over the open wooden box and drops it inside.")),
    ("D09", "atipik"): dict(sure=8, soz="Blokları kutuya koy", denendi=True, metin=(
        "the {A} says in Turkish the short sentence Blokları kutuya koy, once, without pointing. The {C} picks up one "
        "cube, moves it toward the open wooden box and holds it above the box, but does not let go; {P} brings the "
        "cube back and keeps holding it.")),
    ("D10", "tipik"): dict(sure=10, soz=None, denendi=True, metin=(
        "the {C} picks up the red crayon from the floor next to the paper and scribbles back and forth on the blank "
        "white paper, leaving clearly visible red lines, and keeps holding the crayon in {P2} hand.")),
    ("D10", "atipik"): dict(sure=10, soz=None, denendi=False, metin=(
        "the {C} picks up the red crayon, looks at it, taps it lightly on the floor and puts it down again without "
        "making any marks on the white paper.")),
}
# D03 (istemek için işaret) ve D04 (mış gibi oyun) henüz HappyWan'da denenmedi; şablona eklenmedi.


def doldur(s, t):
    return s.format(C=t["cocuk"], P=t["zamir"], P2={"she": "her", "he": "his"}[t["zamir"]],
                    P3={"she": "her", "he": "him"}[t["zamir"]], A=t["yetiskin"],
                    A2={"father": "his", "mother": "her"}[t["yetiskin"]], A3={"father": "he", "mother": "she"}[t["yetiskin"]],
                    N=t["cocuk_adi"], T=t.get("hedef_oyuncak", "the toy on the shelf"))


def gruplara_ayir(t):
    """3 parçalık kart düzeni: 'parcalar' verildiyse aynen, yoksa 'kartlar' malzeme grubuna göre."""
    if "parcalar" in t:
        duzen = [list(map(tuple, p)) for p in t["parcalar"]]
    else:
        duzen = [[], [], []]
        for kart, profil in t["kartlar"]:
            g = GRUP.get(kart)
            if g is None:
                raise SystemExit(f"{kart}: grup tanımlı değil (D03/D04 henüz denenmedi)")
            if len(duzen[g]) >= PARCA_UYARAN_MAX:         # grup doluysa boş yeri olan sonraki parçaya
                g = next((j for j in range(PARCA_SAYISI) if len(duzen[j]) < PARCA_UYARAN_MAX), None)
                if g is None:
                    raise SystemExit("en çok 9 uyaran sığar")
            duzen[g].append((kart, profil))
    if len(duzen) != PARCA_SAYISI or any(len(p) != PARCA_UYARAN_MAX for p in duzen):
        raise SystemExit(f"{PARCA_SAYISI} parça ve her parçada tam {PARCA_UYARAN_MAX} uyaran olmalı "
                         f"(şu an: {[len(p) for p in duzen]}); boş yer uzun bekleme demek")
    kartlar = [k for p in duzen for k, _ in p]
    if "D08" in kartlar and "D10" in kartlar and kartlar.index("D08") < kartlar.index("D10"):
        raise SystemExit("D08 (kalemi ver) D10'dan (karalama) sonra gelmeli: boya önce çocuğun elinde olmalı")
    return duzen


def parcalara_bol(t):
    """Her parça 45 sn. Olay süreleri kütüphaneden; artan süre olaylar arası (ve son olay ile kapanış arası) boşluklara
    eşit dağıtılır. Dönüş: [(olaylar, 45), ...]"""
    bosluk = int(t.get("bosluk_s", BOSLUK_S))
    if not 4 <= bosluk <= 5:
        raise SystemExit("bosluk_s 4–5 sn olmalı")
    out = []
    for i, parca in enumerate(gruplara_ayir(t)):
        bas = TABAN_S if i == 0 else ACILIS_S
        son_pay = KAPANIS_S if i < PARCA_SAYISI - 1 else SON_KAPANIS_S
        olaylar = []
        for kart, profil in parca:
            k = KARTLAR.get((kart, profil))
            if k is None:
                raise SystemExit(f"{kart} {profil}: şablonda yok")
            olaylar.append(dict(kart=kart, profil=profil, **k))
        if not olaylar:
            out.append(([], PARCA_S)); continue
        dolu = sum(o["sure"] for o in olaylar)
        son_parca = i == PARCA_SAYISI - 1
        # Parça 1–2: artan süre yalnız olaylar ARASINA (son olaydan sonra 7 sn durgun kapanış zaten tampon).
        # Parça 3: kapanış kısa; artan süre son olaydan sonrası dahil eşit dağıtılır.
        aralik_sayisi = len(olaylar) if son_parca else len(olaylar) - 1
        artan = PARCA_S - bas - dolu - son_pay
        gereken = (len(olaylar) - 1) * bosluk
        if artan < gereken:
            raise SystemExit(f"parça {i + 1}: uyaranlar sığmıyor (artan {artan} sn, gereken {gereken})")
        ara = artan / aralik_sayisi if aralik_sayisi else 0.0
        if ara > BOSLUK_MAX_S:
            raise SystemExit(f"parça {i + 1}: olaylar arası {ara:.1f} sn boş kalıyor (en çok {BOSLUK_MAX_S}); "
                             f"daha uzun süreli bir uyaran ekleyin")
        saat = float(bas)
        for o in olaylar:
            o["bas"] = round(saat)
            saat += o["sure"] + ara
        out.append((olaylar, PARCA_S))
    return out


def prompt_yaz(t, olaylar, ilk, son_parca, parca_no=1):
    giris = (f"One continuous {PARCA_S} second shot" + ("" if ilk else " that continues seamlessly from the first frame") +
             ". Static locked camera with no camera movement, no zoom and no pan; the same room, the same two people "
             "and the same clothing as the first frame. Natural documentary realism, soft daylight, real-time motion, "
             f"no cuts. The {t['yetiskin']} stays seated on the floor the whole time; "
             f"{doldur('{A2}', t)} hands rest in {doldur('{A2}', t)} lap unless stated otherwise and "
             f"{doldur('{A3}', t)} never touches the {t['cocuk']}. {doldur('{A2}', t).capitalize()} voice is {t['ses_tarifi']}. "
             f"The {t['cocuk']} keeps a calm, neutral face and does not smile unless stated otherwise.")
    satirlar = [giris]
    if ilk:
        satirlar.append(f"From second 0 to second 5 the {t['cocuk']} calmly plays with the toys in front of "
                        f"{doldur('{P3}', t)}, looking down at them.")
    else:
        satirlar.append(f"From second 0 to second {ACILIS_S} both stay calm and almost still, exactly as in the first "
                        f"frame, with no sudden movement.")
    for o in olaylar:
        cumle = f"At second {o['bas']} " + doldur(o["metin"], t)
        if o.get("soz"):
            cumle += f" The {t['yetiskin']} says it only once and does not repeat it."
        satirlar.append(cumle)
    import zlib
    tohum = zlib.crc32(t["kimlik"].encode())
    son = (max(o["bas"] + o["sure"] for o in olaylar) + 1) if olaylar else (TABAN_S if ilk else ACILIS_S)
    # olaylar arası ve son olaydan sonraki doğal oyun (her parçada farklı oyunlar, dönüşümlü)
    ara_oyun = doldur(OYUNLAR[(tohum + parca_no) % len(OYUNLAR)], t)
    son_oyun = doldur(OYUNLAR[(tohum + parca_no + 3) % len(OYUNLAR)], t)
    satirlar.append(f"Between the events the {t['cocuk']} keeps playing naturally on {doldur('{P2}', t)} own, for "
                    f"example the {t['cocuk']} {ara_oyun}; " + doldur(OYUN_KURALI, t))
    son_bitis = PARCA_S if son_parca else PARCA_S - KAPANIS_S
    if son < son_bitis:
        satirlar.append(f"From second {son} to second {son_bitis} the {t['cocuk']} keeps playing naturally on "
                        f"{doldur('{P2}', t)} own: the {t['cocuk']} {son_oyun}. Nobody speaks.")
    if not son_parca:
        # videoya göre başlangıç + parça sırası → aynı videoda ardışık parçalar asla aynı pozu almaz
        poz = KAPANIS_POZLARI[(tohum + parca_no - 1) % len(KAPANIS_POZLARI)]
        satirlar.append(f"Only in the last {KAPANIS_S} seconds, from second {PARCA_S - KAPANIS_S} to second {PARCA_S}, "
                        f"the play settles into a calm, natural pause and nobody speaks: " + doldur(poz, t) +
                        " The very last frame is almost motionless.")
    # Sessizlik kuralı (2026-12-12, seri 1 v1 parça 2: yönerge 11 sn erken ve art arda iki kez söylendi):
    # konuşmanın yalnız belirtilen saniyelerde olduğu ve öncesinde/sonrasında tam sessizlik açıkça yazılır.
    # Zaman kuralı (2026-12-12): model olayları hep ÖNE çekiyor (−1…−11 sn); her olay belirtilen saniyeden önce başlamaz.
    if olaylar:
        satirlar.append("Timing rule: the events above happen in this order and none of them starts earlier than its "
                        "stated second (" + ", ".join(f"second {o['bas']}" for o in olaylar) + "); between them the "
                        f"{t['cocuk']} just keeps playing calmly and nothing new happens.")
    konusma_anlari = [o["bas"] for o in olaylar if o.get("soz")]
    A, A3 = t["yetiskin"], doldur("{A3}", t)
    if konusma_anlari:
        anlar = " and at second ".join(str(s) for s in konusma_anlari)
        satirlar.append(f"Silence rule: the {A} speaks only at second {anlar}. Before that, in between and afterwards "
                        f"{A3} stays completely silent with {doldur('{A2}', t)} mouth closed; {A3} never speaks early, "
                        f"never repeats or rephrases a sentence, and says nothing else.")
    else:
        satirlar.append(f"Silence rule: nobody speaks at any time in this shot; the {A} stays completely silent with "
                        f"{doldur('{A2}', t)} mouth closed.")
    satirlar.append(f"Only the {t['yetiskin']} speaks, and only the Turkish words described above. Quiet room ambience, "
                    "no music. No on-screen text, no subtitles, no captions, no logos, no watermark.")
    p = "\n".join(satirlar)
    if YASAK.search(p):
        raise SystemExit("promptta klinik terim var")
    return p


def uret(t, cikis):
    os.makedirs(cikis, exist_ok=True)
    parcalar = parcalara_bol(t)
    plan = dict(kimlik=t["kimlik"], baslangic_gorseli=t["baslangic_gorseli"], parcalar=[], uyarilar=[])
    ifadeler, kayma = [], 0.0
    for i, (olaylar, sure) in enumerate(parcalar):
        p = prompt_yaz(t, olaylar, i == 0, i == len(parcalar) - 1, i + 1)
        yol = os.path.join(cikis, f"{t['kimlik']}_parca{i + 1}.txt")
        open(yol, "w", encoding="utf-8").write(p)
        # parça kapısı için parça içi beklenen ifadeler (yerel saniye, parça içi beklenen sayı)
        yerel = {}
        for o in olaylar:
            if o["soz"]:
                m = doldur(o["soz"], t)
                yerel.setdefault(m, dict(metin=m, plan_s=o["bas"], beklenen_sayi=0, kart=o["kart"]))["beklenen_sayi"] += 1
        plan["parcalar"].append(dict(prompt=yol, saniye=sure, olaylar=[(o["kart"], o["profil"], o["bas"]) for o in olaylar],
                                     ifadeler=list(yerel.values())))
        for o in olaylar:
            if not o["denendi"]:
                plan["uyarilar"].append(f"{o['kart']} {o['profil']} HappyWan'da henüz denenmedi")
            if o["soz"]:
                ifadeler.append(dict(metin=doldur(o["soz"], t), plan_s=kayma + o["bas"], kart=o["kart"], profil=o["profil"]))
        kayma += sure
    # aynı ifade birden çok kez geçiyorsa beklenen sayı
    say = {}
    for e in ifadeler:
        say[e["metin"]] = say.get(e["metin"], 0) + 1
    kk = dict(ad=t["kimlik"], parca_sinirlari_s=[PARCA_S * (i + 1) for i in range(len(parcalar) - 1)],
              ifadeler=[dict(e, beklenen_sayi=say[e["metin"]]) for e in
                        {e["metin"]: e for e in ifadeler}.values()],
              kartlar=[list(k) for p in gruplara_ayir(t) for k in p])
    json.dump(kk, open(os.path.join(cikis, f"{t['kimlik']}_kalite_tanimi.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    plan["kalite_tanimi"] = os.path.join(cikis, f"{t['kimlik']}_kalite_tanimi.json")
    toplam = sum(s for _, s in parcalar)
    plan["toplam_sure_s"] = toplam
    plan["tahmini_ucret_usd"] = dict(liste=round(0.05 * toplam, 2), indirimli=round(0.025 * toplam, 2))
    json.dump(plan, open(os.path.join(cikis, f"{t['kimlik']}_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return plan


if __name__ == "__main__":
    t = json.load(open(sys.argv[1], encoding="utf-8-sig"))
    print(json.dumps(uret(t, sys.argv[2]), ensure_ascii=False, indent=1))
