"""
Pająk z kartonu - pająk, który mieszka na pulpicie (pygame).

Co się dzieje:
  1. Na pulpicie pojawia się karton, otwiera się i wychodzi z niego pająk.
  2. Pająk łazi po ekranie. Kliknij go (raz albo kilka razy) - podskakuje,
     a jak się wkurzy, goni kursor, łapie go, trzyma i rzuca. Dopóki kursor
     nie wyląduje, nie da się ruszać myszką.
  3. Po chwili łapie karton przednimi nogami i tyłem wyciąga go za ekran.
  4. Przyciąga okno PowerShella i stuka w nie nogami: "cd Desktop", a potem
     polecenie, które naprawdę tworzy plik tekstowy na pulpicie.
  5. Wyciąga plik z okna i go zjada (plik naprawdę znika). Możesz mu go
     wyrwać - złap ikonę myszką i ciągnij. Jak wygrasz, plik zostaje
     na pulpicie, a pająk się wkurza.
  6. Po wszystkim sam zamyka PowerShella, klikając X. Jak spróbujesz złapać
     okno, wyrywa z niego X i nosi go na plecach, dopóki nie skończy.
  7. Prawy przycisk na dowolnym pliku -> "Feed spider": pająk podchodzi, bierze
     plik i go zjada (plik ląduje w Koszu, można go przywrócić).
  8. Prawy przycisk na pulpicie -> "Put out a spider box": klikaj pająka, aż się
     zmęczy, i przeciągnij go do kartonu - karton się zamyka i koniec.
  9. Żyje po swojemu: z nudów tka pajęczynę (można ją rozerwać, broni jej), czasem
     gryzie myszkę (przez 5 s sama ucieka), a z menu pulpitu można mu dać małą klatkę.
     Ctrl+Alt + przeciąganie rysuje ściany, których nie przejdzie. Czasem kradnie literkę,
     a zamiast rzucić myszką potrafi ją przywiązać w kącie (potrząśnij, żeby się zerwała).
 10. Mieszka na pulpicie (na wszystkich monitorach). Co jakiś czas
     przynosi PowerShella (albo wciska Win+R i wpisuje "powershell"), wpisuje jakieś polecenie (Get-Date, lista procesów,
     muchy...) i zjada wynik z okna, literka po literce. ESC kończy.

Pająk naprawdę chodzi: każda stopa przyczepia się do punktu na ekranie,
a kiedy ciało odejdzie za daleko, noga odrywa się i przyczepia dalej.
Kolana liczone są z długości nóg (kinematyka odwrotna). Cały pająk składany
jest co klatkę z prawdziwych znaków braille'a (⠁⠂⣿...).

Grafika kartonu: "Isometric Box" autorstwa Copperbadge, licencja CC-BY 4.0
https://opengameart.org/content/isometric-box

Uruchom:  python spider.py            (na pulpicie)
          python spider.py --window   (w zwykłym oknie)
          python spider.py --gentle   (nie kradnie literek i nie gryzie myszki)
"""

import base64
import ctypes
import ctypes.wintypes
import io
import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.parse

# Uruchomiony wprost albo przez spider.py (a nie tylko zaimportowany, np. w testach).
# spider.py korzysta ze skompilowanej wersji z __pycache__ - startuje szybciej i zajmuje mniej pamięci.
URUCHOMIONY = __name__ == "__main__" or os.path.basename(sys.argv[0]).lower() == "spider.py"
PROGRAM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spider.py")
if not os.path.isfile(PROGRAM):
    PROGRAM = os.path.abspath(__file__)

# Menu "Feed spider" (prawy przycisk na pliku) uruchamia ten plik z --feed <plik>.
# Ta kopia tylko przekazuje plik działającemu pająkowi przez folder-kolejkę i kończy się.
FOLDER_DANYCH = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "SpiderFromBox")
KOLEJKA_KARMIENIA = os.path.join(FOLDER_DANYCH, "feed")
NAZWA_MUTEKSU = "Local\\SpiderFromBoxIsRunning"


def pajak_dziala():
    if sys.platform != "win32":
        return False
    k = ctypes.windll.kernel32
    k.OpenMutexW.restype = ctypes.c_void_p
    uchwyt = k.OpenMutexW(0x00100000, False, NAZWA_MUTEKSU)   # SYNCHRONIZE
    if uchwyt:
        k.CloseHandle(ctypes.c_void_p(uchwyt))
        return True
    return False


def pythonw():
    sciezka = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return sciezka if os.path.isfile(sciezka) else sys.executable


def zglos(dane):
    """Wkłada zlecenie (plik do zjedzenia albo karton) do kolejki, razem z pozycją kursora."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    os.makedirs(KOLEJKA_KARMIENIA, exist_ok=True)
    pkt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pkt))
    nazwa = os.path.join(KOLEJKA_KARMIENIA, f"{time.time_ns()}_{os.getpid()}")
    with open(nazwa + ".tmp", "w", encoding="utf-8") as f:
        json.dump({**dane, "x": pkt.x, "y": pkt.y, "t": time.time()}, f)
    os.replace(nazwa + ".tmp", nazwa + ".json")
    if not pajak_dziala():
        # pająk nie żyje? to go wypuszczamy (zje plik, jak już wyjdzie z kartonu)
        tu = PROGRAM
        subprocess.Popen([pythonw(), tu], cwd=os.path.dirname(tu), creationflags=0x00000008 | 0x00000200)


def zmien_wpisane(tekst, nazwa, uzupelnienie, ostatnie):
    """Jak zmienia się wpisywana linia po Backspace / Tab / strzałce w górę."""
    if nazwa == "bs":
        return tekst[:-1]
    if nazwa == "gora":
        return ostatnie
    slowo = re.search(r"\S*$", tekst).group()
    return tekst[:len(tekst) - len(slowo)] + (uzupelnienie or slowo)


def konsola_pomocnik(pid):
    """Osobny, mały proces: podłącza się do konsoli prawdziwego PowerShella i robi to, co każe
    pająk (linie JSON na wejściu): wpisuje znaki prosto do tej konsoli (nie przez klawiaturę,
    więc nic nie trafia do innych okien), czyta, co jest na ekranie, i zjada litery."""
    W = ctypes.wintypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    wej, wyj = sys.stdin.buffer, sys.stdout.buffer       # rury do pająka (zanim dołączymy do konsoli)

    def odpowiedz(d):
        wyj.write((json.dumps(d) + "\n").encode("utf-8"))
        wyj.flush()

    k32.FreeConsole()
    if not k32.AttachConsole(pid):
        odpowiedz({"blad": "attach"})
        return
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.c_void_p]
    hin = ctypes.c_void_p(k32.CreateFileW("CONIN$", 0xC0000000, 3, None, 3, 0, None))
    hout = ctypes.c_void_p(k32.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None))

    class KEY(ctypes.Structure):
        _fields_ = [("bKeyDown", W.BOOL), ("wRepeatCount", W.WORD), ("wVirtualKeyCode", W.WORD),
                    ("wVirtualScanCode", W.WORD), ("UnicodeChar", W.WCHAR), ("dwControlKeyState", W.DWORD)]

    class REC(ctypes.Structure):
        _fields_ = [("EventType", W.WORD), ("_wyrownanie", W.WORD), ("Event", KEY)]

    class COORD(ctypes.Structure):
        _fields_ = [("X", W.SHORT), ("Y", W.SHORT)]

    class CSBI(ctypes.Structure):
        _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD), ("wAttributes", W.WORD),
                    ("srWindow", W.SMALL_RECT), ("dwMaximumWindowSize", COORD)]

    odpowiedz({"ok": True})
    n = W.DWORD()
    while True:
        linia = wej.readline()
        if not linia:
            return
        try:
            d = json.loads(linia)
        except ValueError:
            continue
        k = d.get("k")
        if k == "pisz":
            for z in d["t"]:
                vk = 0x0D if z == "\r" else u32.VkKeyScanW(z)
                shift = 0x10 if (vk >> 8) & 1 else 0
                rek = (REC * 2)(REC(1, 0, KEY(1, 1, vk & 0xFF, 0, z, shift)), REC(1, 0, KEY(0, 1, vk & 0xFF, 0, z, shift)))
                k32.WriteConsoleInputW(hin, rek, 2, ctypes.byref(n))
        elif k == "klawisz":
            vk, z, fl = {"bs": (0x08, "\x08", 0), "tab": (0x09, "\t", 0), "gora": (0x26, "\0", 0x100)}[d["nazwa"]]
            rek = (REC * 2)(REC(1, 0, KEY(1, 1, vk, 0, z, fl)), REC(1, 0, KEY(0, 1, vk, 0, z, fl)))
            k32.WriteConsoleInputW(hin, rek, 2, ctypes.byref(n))
        elif k == "stan":
            info = CSBI()
            k32.GetConsoleScreenBufferInfo(hout, ctypes.byref(info))
            okno = info.srWindow
            szer = okno.Right - okno.Left + 1
            wiersze = []
            for y in range(okno.Top, okno.Bottom + 1):
                b = ctypes.create_unicode_buffer(szer + 1)
                k32.ReadConsoleOutputCharacterW(hout, b, szer, COORD(okno.Left, y), ctypes.byref(n))
                wiersze.append(b.value[:n.value].rstrip())
            odpowiedz({"kx": info.dwCursorPosition.X - okno.Left, "ky": info.dwCursorPosition.Y - okno.Top,
                       "top": okno.Top, "w": szer, "h": okno.Bottom - okno.Top + 1, "rows": wiersze})
        elif k == "zmaz":
            k32.WriteConsoleOutputCharacterW(hout, " " * d["n"], d["n"], COORD(d["x"], d["y"]), ctypes.byref(n))
        elif k == "koniec":
            return


if URUCHOMIONY and "--feed" in sys.argv:
    i = sys.argv.index("--feed")
    if i + 1 < len(sys.argv):
        zglos({"path": os.path.abspath(sys.argv[i + 1])})
    sys.exit(0)
if URUCHOMIONY and "--box" in sys.argv:
    zglos({"typ": "box"})
    sys.exit(0)
if URUCHOMIONY and "--cage" in sys.argv:
    zglos({"typ": "cage"})
    sys.exit(0)
if URUCHOMIONY and "--fly" in sys.argv:
    zglos({"typ": "fly"})
    sys.exit(0)
if URUCHOMIONY and "--console-helper" in sys.argv:
    konsola_pomocnik(int(sys.argv[sys.argv.index("--console-helper") + 1]))
    sys.exit(0)

# pygame wciąga numpy, a ono rezerwuje po ok. 32 MB na każdy rdzeń procesora (u mnie 500 MB!),
# chociaż pająk niczego w nim nie liczy. Jeden wątek wystarczy.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import pygame  # noqa: E402  (dopiero tutaj - --feed ma działać szybko)

FPS = 60
TRYB_OKNA = "--okno" in sys.argv or "--window" in sys.argv or sys.platform != "win32"
ROZMIAR_OKNA = (1280, 800)   # tylko dla --okno
TLO_OKNA = (24, 26, 34)
KLUCZ = (255, 0, 255)        # ten kolor będzie przezroczysty na pulpicie

FOLDER = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Zachowanie
# ---------------------------------------------------------------------------
CZAS_PRZED_KARTONEM = 15.0   # tyle łazi (i można go drażnić), zanim zabierze karton
PREDKOSC_SPACERU = (230, 460)  # px/s - od najwolniejszego do najszybszego biegu
CIERPLIWOSC = (1, 3)         # po tylu kliknięciach się wkurza (losowo z tego zakresu)
CZAS_GONITWY = 10.0          # najdłużej goni myszkę, potem odpuszcza
CZAS_TRZYMANIA = 1.4         # tyle trzyma złapaną myszkę, zanim ją rzuci
CZAS_JEDZENIA = 6.0          # ile trwa zjedzenie pliku (tyle masz czasu, żeby mu go wyrwać)
SILA_DO_WYRWANIA = 1.6       # jak długo i mocno trzeba ciągnąć, żeby wyrwać plik
NAZWA_PLIKU = "spider"       # plik na pulpicie: spider.txt (albo spider_2.txt, jeśli już jest)
# W poleceniach: \x08 = Backspace, \x18 = strzałka w górę (poprzednie polecenie),
# \t[pełne słowo] = Tab, który dopełnia słowo.
BLAD_PS = re.compile(r"not recognized|CategoryInfo|FullyQualifiedErrorId|Exception|Cannot find|could not find|"
                     r"Attempted to divide", re.I)
ATRAKCJE = ["mucha", "wylinka", "jajo", "okno", "mucha", "okno"]
SCENKI_Z_BLEDEM = [
    # celowa literówka -> czerwony błąd -> strzałka w górę i poprawka
    ["Get-Procces", "\x18\x08\x08\x08\x08cess | sort WS -Desc | select -First 5 Name"],
    ["Get-Dat", "\x18e -Format 'HH:mm:ss'"],
    ["eat fly", "'nom nom nom nom'"],
    ["cd C:\\nowhere", "cd C:\\Windows", "dir -Name | select -First 5"],
    ["Get-Randm 1,2,3", "\x18" + "\x08" * 15 + "Get-Random 1,2,3"],
    ["Write-Hst 'help'", "Write-Host 'help'"],
]
SCENKI_Z_TABEM = [
    ["Get-Proc\t[Get-Process] | sort WS -Desc | select -First 5 Name"],
    ["Get-Chil\t[Get-ChildItem] C:\\Windows -Name | select -First 6"],
    ["Get-Ran\t[Get-Random] -Count 3 -InputObject 'fly','moth','gnat','ant'"],
]
SCENKI_KOLOROWE = [
    ["Write-Host 'spider mode: ON' -ForegroundColor Green"],
    ["Write-Host 'WARNING: hungry spider' -ForegroundColor Red -BackgroundColor Black"],
    ["'red','yellow','cyan','magenta' | % { Write-Host \"$_ fly\" -ForegroundColor $_ }"],
    ["Write-Host ('=' * 20) -ForegroundColor DarkGray; Write-Host ' WEB ' -ForegroundColor Cyan; Write-Host ('=' * 20) -ForegroundColor DarkGray"],
]
SCENKI_NOWE = [
    ["function Get-Fly { 'bz' + 'z' * (Get-Random -Min 1 -Max 9) }", "1..5 | % { Get-Fly }"],
    ["$web = 1..4 | % { '\\' + '_' * $_ + '|' + '_' * $_ + '/' }", "$web"],
    ["$legs = @{ left = 4; right = 4 }", "$legs.left + $legs.right", "'all here. good.'"],
    ["'/\\oo/\\' ; '  ||  '", "'self portrait'"],
    ["1..3 | % { \"trap $_ : \" + ('empty','FLY!' | Get-Random) }"],
    ["while (($n = Get-Random -Max 9) -ne 8) { \"$n legs? no\" }; '8 legs. perfect.'"],
    # pająk sprawdza, co u Ciebie (same odczyty, nic nie zmienia)
    ["$h = (Get-Date).Hour; if ($h -lt 6) { 'why are you awake?' } elseif ($h -lt 12) { 'good morning. fly?' } elseif ($h -lt 18) { 'good afternoon. fly?' } else { 'good evening. i am hungry.' }"],
    ["$up = (Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime; \"up for $([int]$up.TotalMinutes) minutes\""],
    ["(Get-Date).DayOfWeek"],
    ["Get-PSDrive C | select Name, @{n='FreeGB';e={[int]($_.Free/1GB)}}"],
    ["1..8 | % { \"leg $_\" }"],
    ["'spider' -split '' | ? { $_ } | % { $_.ToUpper() }"],
    ["$env:USERNAME.Length; 'letters in your name. i ate none.'"],
    ["Get-Process | measure | % { \"$($_.Count) processes. zero are flies.\" }"],
    ["[math]::Round([math]::PI * 8, 2)"],
    ["Get-Random -InputObject 'fly','moth','mosquito','beetle'"],
    ["'web' * 5"],
]
POLECENIA_ZAMOWIENIA = [
    'Write-Host "ordering one more spider..." -ForegroundColor Yellow',
    'Start-Sleep 1',
    'Write-Host "order confirmed. delivery: 1 box" -ForegroundColor Green',
]
PAMIETNIK = os.path.join(FOLDER_DANYCH, "diary.txt")
WPISY_PAMIETNIKA = {
    "kradnie_x": "stole the close button again",
    "kradnie_min": "stole the minimize button",
    "gryzie": "bit the mouse. it walked sideways",
    "wiaze": "tied the mouse to the wall with a web",
    "idzie_tkac": "got bored and spun a web",
    "spi": "took a nap in the web",
    "oglada": "watched a movie with popcorn",
    "w_klatce": "got put in a tiny cage. rude",
    "do_kartonu": "got put in a box. will escape",
    "niesie_litere": "stole a letter and ate it",
    "rzuca": "threw the mouse across the screen",
    "www_pisze": "looked up spiders on Wikipedia",
    "ucieczka": "escaped from the box",
    "eks_w_pasku": "minimized myself. nobody found me",
    "mucha_je": "caught a fly. best day ever",
    "wylinka": "got too big for my skin. left it on the desktop",
    "jajo_sklada": "laid an egg sac. do not touch",
    "tanczy": "danced to your music",
    "glaskany": "got petted. tell no one",
    "okno_siedzi": "sat on your window. it is mine now",
    "rywal": "ordered another spider. it was annoying. into the bin it went",
    "nitka_spada": "swung on a thread right above the cursor",
    "eks_wygnany": "got chased out of File Explorer. rude",
}
TRESCI_PLIKU = ["spider was here", "do not eat. mine.", "8 legs good 2 legs bad", "fly recipes vol. 1",
                "i know what you typed (one letter)", "property of spider", "if found, return to web",
                "dear diary: stole X again", "bzz bzz said the lunch"]
PRZERWA_MIEDZY_SESJAMI = (25, 55)  # s: co tyle przynosi PowerShella i coś w nim wpisuje
SZANSA_PLIKU = 0.3           # jak często zamiast przekąski znowu robi (i zjada) plik na pulpicie
SZANSA_WIN_R = 0.45          # jak często otwiera PowerShella przez Win+R, zamiast wyciągać go zza ekranu
BEZRUCH = 6 * 60.0            # tyle sekund bez ruchu myszki -> idzie w najdalszy kąt i tka ogromną pajęczynę
SZANSA_PRZEGLADARKI = 0.25    # jak często zamiast PowerShella otwiera swoją przeglądarkę i czyta o pająkach
CO_ILE_LITERA = (40.0, 90.0)  # co ile sekund (gdy piszesz) czasem kradnie ostatnią literkę
SZANSA_WIAZANIA = 0.5         # jak często zamiast rzucić myszką przywiązuje ją w kącie
CZAS_NA_UWIEZI = 30.0         # po tylu sekundach pajęczyna i tak puszcza
OGLADANIE = 180.0             # tyle sekund jedno okno z dźwiękiem / na pełnym ekranie = oglądasz coś
POLECENIE_POPCORN = '1..6 | % { "POP! " * (Get-Random -Min 2 -Max 7) }; "popcorn ready!"'
STRACH = 0.88                 # jak często omija monitor, na którym coś robisz
MIN_CZAS_ZAMOWIENIA = 90.0    # tyle sekund wolnego życia, zanim w ogóle zamówi drugiego pająka
SZANSA_ZAMOWIENIA = 0.35      # szansa, że sesja w PowerShellu to zamówienie drugiego pająka
SZANSA_EKSPLORATORA = 0.22    # jak często zamiast PowerShella otwiera Eksplorator plików i się w nim chowa
UKRYTY_W_OKNIE = (16.0, 34.0) # tyle sekund siedzi zminimalizowany, zanim sam wyjdzie
CO_ILE_ATRAKCJA = (30.0, 60.0)  # co ile sekund wolnego życia: mucha / wylinka / jajo / siadanie na oknie
CO_ILE_TANIEC = (80.0, 160.0)   # po tylu sekundach może znowu zatańczyć, jeśli gra muzyka
CZAS_JAJA = (22.0, 35.0)        # tyle czasu małe siedzą w kokonie
ILE_MALYCH = 7
PASEK_OKNA = 0                  # tylko dla --okno: wysokość udawanego paska zadań
NUDA = (45.0, 75.0)           # po tylu sekundach tego samego w kółko robi sobie pajęczynę
CO_ILE_NITKA = (70.0, 150.0)  # co ile sekund czasem zjeżdża na nitce nad kursor i się huśta
CO_ILE_GRYZIE = (60.0, 130.0) # co ile sekund czasem przychodzi ugryźć myszkę
CZAS_JADU = 5.0               # tyle sekund myszka sama ucieka po ugryzieniu
if "--gentle" in sys.argv:      # łagodny: nie kradnie literek i nie gryzie myszki (rzuca nią tylko, gdy go wkurzysz)
    CO_ILE_LITERA = CO_ILE_GRYZIE = (1e9, 1e9 + 1)
SKALA_W_OKNIE = 0.55          # w Eksploratorze pająk się kurczy, żeby się zmieścić
SKALA_W_KLATCE = 0.27         # w małej klatce pająk jest mały
CZAS_W_PUDELKU = 30.0         # po tylu sekundach w kartonie wydostaje się i sam wynosi karton do Kosza
PRAWDZIWY_POWERSHELL = True   # na pulpicie pająk otwiera prawdziwego PowerShella (Windows Terminal)
WYTRZYMALOSC = (5, 8)         # ile kliknięć, zanim się zmęczy (kiedy na pulpicie stoi karton)

# ---------------------------------------------------------------------------
# Wygląd i chód pająka
# ---------------------------------------------------------------------------
# Pająk rysowany jest prawdziwymi znakami braille'a (⠁⠂⣿...) z czcionki, na stałej
# siatce znaków - jak tekst w terminalu. Co klatkę składamy go od nowa ze znaków.
CZCIONKA = "segoeuisymbol"   # czcionka Windows, która ma znaki braille'a
ROZMIAR_CZCIONKI = 14
ROZMIAR_KROPKI = 4           # odstęp kropek braille'a w pikselach (znak = 2x4 kropki)
KOLOR_ZNAKOW = (235, 235, 235)
KOLOR_ZLY = (235, 45, 35)    # kolor wkurzonego pająka
KOLOR_CIENIA = (20, 20, 20)  # cień pod znakami, żeby było go widać na jasnej tapecie
PROG_KROKU = 15 * ROZMIAR_KROPKI  # jak daleko stopa może zostać w tyle, zanim noga zrobi krok
WYPRZEDZENIE = 0.12          # s: noga stawiana jest tam, gdzie ciało będzie za chwilę
MAX_OBROT = 260              # stopni na sekundę - szybciej nogi nie nadążają
SKALA_KARTONU = 3

# bit znaku braille'a -> (x, y) kropki w siatce 2x4
BITY_BRAILLE = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3)]
BIT_KROPKI = {xy: 1 << bit for bit, xy in enumerate(BITY_BRAILLE)}

# Budowa pająka z pajak.txt (w kropkach). Obrazek jest symetryczny,
# więc wszystko opisujemy dla lewej strony, a prawa to lustrzane odbicie.
OS_SYMETRII = 29.5           # pionowa oś symetrii
TULOW = (10, 56, 90)         # tułów: |x - oś| <= 10 i 56 <= y <= 90
SRODEK_TULOWIA = (29.5, 72)
# Granica między wewnętrzną a zewnętrzną nogą (y -> x) - górna i dolna para.
GRANICA_GORNA = [(0, 7), (16, 7), (40, 11), (50, 17), (55, 22.5), (58, 24.5), (62, 26)]
GRANICA_DOLNA = [(62, 20), (64, 23), (66, 20), (68, 16), (75, 10.5), (80, 8), (90, 6.5), (120, 6.5)]
# Biodra lewych nóg: 1 = przednia ... 4 = tylna
BIODRA = {1: (25, 57), 2: (21, 58), 3: (22, 67), 4: (19, 64)}
PRZEDNIE = (("L", 1), ("P", 1))

# Ikona pliku (ASCII art) - zwykła kartka z zagiętym rogiem i linijkami tekstu
IKONA_PLIKU = [
    ' _______   ',
    '|       |\\ ',
    '| ----- |_\\',
    '| ------- |',
    '| -----   |',
    '| ------  |',
    '| ----    |',
    '|_________|',
]

# Co pająk "mówi" - nie zna ludzkich słów, tylko piszczy znakami i bitami
ODGLOSY_KLIKNIECIE = ["!", "!!", "?!", "!!!!", "11!!", "???!!?!", "!?!?"]
ODGLOSY_ZLOSC = ["!!!!", "11!!!", "!!1!1!", "#@!%"]
ODGLOSY_JEDZENIE = ["0101", "01", "0110", "1001"]
ODGLOSY_SZARPANIE = ["!!!!", "11!!", "!!1!1", "0101!!", "???!!?!"]
ODGLOS_BEKNIECIE = "*01111*"
ODGLOSY_ZMECZENIE = ["...", "@_@", "~_~", "!?..", "0_0", "-_-"]
ODGLOSY_KRADZIEZ = ["!!!!", "11!!", "0101!!", "!!1!", "MINE!!1"]

# Przekąski: polecenia, które pająk wpisuje do PowerShella, a potem zjada ich wynik
# z okna, znak po znaku. Wszystkie tylko coś wypisują - niczego nie zmieniają ani nie kasują.
# Każda scenka to polecenia wpisywane po kolei (zjada wynik ostatniego). Tylko wypisują tekst:
# niczego nie zmieniają, nie łączą się z siecią i nie pokazują prywatnych rzeczy.
SCENKI = [
    # --- rysunki ---
    ["1..7 | % { ' ' * (7 - $_) + '/\\' * $_ }"],
    ["1,3,5,7,9,7,5,3,1 | % { (' ' * (5 - $_ / 2)) + ('#' * $_) }"],
    ["'  /\\ .-. /\\', ' //\\\\(o o)//\\\\', ' \\\\//( v )\\\\//', '    / ^-^ \\'"],
    ["0..8 | % { ' ' * [int](12 + 10 * [math]::Sin($_ / 1.3)) + '~spider~' }"],
    ["0..7 | % { -join (1..24 | % { '.', ' ', ' ', '*' | Get-Random }) }"],
    ["0..8 | % { -join (1..30 | % { Get-Random '0','1' }) }"],
    ["$w = '|----' * 5; 1..4 | % { $w; $w -replace '-', ' ' }; $w"],
    ["1..8 | % { ' ' * $_ + '\\' + ' ' * (16 - 2 * $_) + '/' }"],
    ["'(o_o)', '(O_O)', '(-_-)', '(^_^)', '(>_<)' | % { \"/\\ $_ /\\\" }"],
    ["8..1 | % { '=' * $_ + '8>' }"],
    # --- jedzenie ---
    ["'fly','moth','gnat','ant','beetle','mosquito' | Get-Random -Count 4"],
    ["1..6 | ForEach-Object { 'fly ' * $_ }"],
    ["$menu = @{ fly = 3; moth = 7; cricket = 12 }", "$menu.GetEnumerator() | sort Value"],
    ["$flies = 20", "while ($flies -gt 0) { \"$flies flies left\"; $flies -= 4 }"],
    ["'soup','pizza','cake' | % { \"$_ with extra flies\" }"],
    ["'crunch ', 'munch ', 'slurp ' | % { $_ * 5 }"],
    ["Get-Random 'BUZZ','bzz','bzzzZ' -Count 3", "'got you!'"],
    # --- o sobie ---
    ["$legs = 8; $eyes = 8", "\"legs: $legs, eyes: $eyes, friends: 0\""],
    ["function bite { 'CHOMP! ' * 3 }", "bite; bite"],
    ["'i am spider', 'this is my desktop', 'you are guest' | % { $_.ToUpper() }"],
    ["-join ('spider rules' -split '' | sort -Descending)"],
    ["$a = 'human'.ToCharArray(); [array]::Reverse($a)", "\"$(-join $a) = food?\""],
    ["'TODO:', '1. eat flies', '2. steal X button', '3. sleep', '4. repeat'"],
    ["Get-Random 'sleep','hunt','web','popcorn' | % { \"today I will: $_\" }"],
    ["'who is a good spider?'", "1..3 | % { 'me ' * $_ }"],
    ["$mood = 'hungry','angry','sleepy' | Get-Random", "\"current mood: $mood\" * 1"],
    # --- gry ---
    ["1..6 | % { \"dice $_ : $(Get-Random -Min 1 -Max 7)\" }"],
    ["'heads','tails' | Get-Random", "'best of one. i win.'"],
    ["'rock','paper','WEB' | Get-Random", "'web beats everything'"],
    ["$n = Get-Random -Max 100", "\"my secret number is $n. do not tell.\""],
    ["1..20 | % { if ($_ % 8 -eq 0) { 'SPIDER' } elseif ($_ % 4 -eq 0) { 'legs' } } "],
    ["$a,$b = 0,1; 1..10 | % { $a; $a,$b = $b,($a+$b) }"],
    ["2..40 | ? { $n = $_; !(2..[math]::Sqrt($n) | ? { $_ -lt $n -and $n % $_ -eq 0 }) }"],
    # --- "hakowanie" na niby ---
    ["'connecting to fly network...'", "1..5 | % { '[' + '#' * ($_ * 4) + '.' * (20 - $_ * 4) + '] ' + $_ * 20 + '%' }"],
    ["'scanning for flies...'", "1..4 | % { \"sector $_ : $(Get-Random 'clear','FLY!','crumbs')\" }"],
    ["1..6 | % { '{0:X8} {1:X8} {2:X8}' -f (Get-Random), (Get-Random), (Get-Random) }"],
    ["'ACCESS DENIED','ACCESS DENIED','ok fine' | % { \">> $_\" }"],
    ["[Convert]::ToString(8, 2)", "'spider' | % { [int[]][char[]]$_ -join ' ' }"],
    ["[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('feed me'))"],
    # --- ciekawostki o komputerze (tylko odczyt) ---
    ["\"$((Get-Date).DayOfWeek) $(Get-Date -Format HH:mm)\"", "'time to eat'"],
    ["(Get-Date -Month 12 -Day 31).DayOfYear - (Get-Date).DayOfYear", "'days left to catch flies'"],
    ["Get-Process | Sort-Object WS -Descending | Select-Object -First 6 Name"],
    ["\"$((Get-Process).Count) processes. zero of them are flies.\""],
    ["Get-Verb | Get-Random -Count 6 | % { \"$($_.Verb)-Fly\" }"],
    ["Get-Command -Verb Get | Get-Random -Count 5 | % Name"],
    ["Get-ChildItem C:\\Windows -Name | Get-Random -Count 6"],
    ["[Enum]::GetNames([ConsoleColor]) | Get-Random -Count 5 | % { \"$_ fly\" }"],
    ["[char[]](65..90) | Get-Random -Count 8 | % { \"$_ is for $_\" + 'zzz' }"],
]


# ---------------------------------------------------------------------------
# Braille: wczytanie obrazka i znaki z czcionki
# ---------------------------------------------------------------------------

def interpoluj(punkty, y):
    if y <= punkty[0][0]:
        return punkty[0][1]
    for (y0, x0), (y1, x1) in zip(punkty, punkty[1:]):
        if y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return punkty[-1][1]


def wczytaj_braille(nazwa):
    """Czyta plik z braille artem i zwraca listę kropek (x, y)."""
    with open(os.path.join(FOLDER, "assets", nazwa), encoding="utf-8") as f:
        linie = f.read().splitlines()
    kropki = []
    for wy, linia in enumerate(linie):
        for wx, znak in enumerate(linia):
            kod = ord(znak) - 0x2800
            if not 0 < kod <= 0xFF:
                continue
            for bit, (dx, dy) in enumerate(BITY_BRAILLE):
                if kod & (1 << bit):
                    kropki.append((wx * 2 + dx, wy * 4 + dy))
    return kropki


def do_ktorej_czesci(x, y):
    """Mówi, czy kropka należy do tułowia, czy do której nogi: None albo ("L"/"P", 1..4)."""
    if abs(x - OS_SYMETRII) <= TULOW[0] and TULOW[1] <= y <= TULOW[2]:
        return None
    strona = "L" if x < OS_SYMETRII else "P"
    xl = x if strona == "L" else 2 * OS_SYMETRII - x   # przenosimy na lewą stronę
    if y < 62:
        noga = 1 if xl > interpoluj(GRANICA_GORNA, y) else 2
    else:
        noga = 3 if xl > interpoluj(GRANICA_DOLNA, y) else 4
    return strona, noga


def znajdz_stawy(czesci):
    """Dla każdej nogi z obrazka znajduje biodro, kolano i koniec (stopę).

    Kolano to miejsce, gdzie noga najbardziej "łamie się" - punkt najdalej
    od prostej biodro-stopa.
    """
    stawy = {}
    for strona in "LP":
        for noga in BIODRA:
            bx, by = BIODRA[noga]
            if strona == "P":
                bx = 2 * OS_SYMETRII - bx
            kropki = [(x, y) for x, y, c in czesci if c == (strona, noga)]
            sx, sy = max(kropki, key=lambda p: math.hypot(p[0] - bx, p[1] - by))
            dl = math.hypot(sx - bx, sy - by)

            def od_prostej(p):
                return abs((sx - bx) * (by - p[1]) - (bx - p[0]) * (sy - by)) / dl

            if strona == "L":
                kolano = max(kropki, key=od_prostej)
            else:
                # obrazek nie jest idealnie symetryczny - bierzemy lustrzane odbicie
                # lewego kolana i najbliższą mu kropkę prawej nogi
                lx, ly = stawy[("L", noga)][1]
                mx = 2 * OS_SYMETRII - lx
                kolano = min(kropki, key=lambda p: math.hypot(p[0] - mx, p[1] - ly))
            stawy[(strona, noga)] = ((bx, by), kolano, (sx, sy))
    return stawy


ZNAKI_BRAILLE = {}


def zrob_znaki_braille(kolor):
    if kolor not in ZNAKI_BRAILLE:
        ZNAKI_BRAILLE[kolor] = _zrob_znaki_braille(kolor)
    return ZNAKI_BRAILLE[kolor]


def _zrob_znaki_braille(kolor):
    """Renderuje wszystkie 255 znaków braille'a z czcionki, przycięte do komórki siatki.

    Mierzymy, gdzie w znaku ⣿ leżą kropki, i tniemy każdy znak tak, żeby jego
    kropki trafiały dokładnie w siatkę co ROZMIAR_KROPKI pikseli.
    """
    s = ROZMIAR_KROPKI
    sciezka = pygame.font.match_font(CZCIONKA)
    if not sciezka:
        return None
    czcionka = pygame.font.Font(sciezka, ROZMIAR_CZCIONKI)

    def tusz(znak):
        maska = pygame.mask.from_surface(czcionka.render(znak, False, (255, 255, 255)))
        prost = maska.get_bounding_rects()
        return prost[0].unionall(prost[1:]) if prost else None

    pelny, jedna = tusz("⣿"), tusz("⠁")
    if not pelny or not jedna:
        return None
    dx = pelny.w - jedna.w
    dy = (pelny.h - jedna.h) / 3
    wyciecie = pygame.Rect(round(pelny.x - (dx - jedna.w) / 2), round(pelny.y - (dy - jedna.h) / 2),
                           round(2 * dx), round(4 * dy))
    znaki = {}
    for kod in range(1, 256):
        warstwy = []
        for k in (KOLOR_CIENIA, kolor):
            pow = czcionka.render(chr(0x2800 + kod), False, k)
            kawalek = pygame.Surface(wyciecie.size, pygame.SRCALPHA)
            kawalek.blit(pow, (-wyciecie.x, -wyciecie.y))
            warstwy.append(pygame.transform.scale(kawalek, (2 * s, 4 * s)))
        znak = pygame.Surface((2 * s + 1, 4 * s + 1), pygame.SRCALPHA)
        znak.blit(warstwy[0], (1, 1))   # cień
        znak.blit(warstwy[1], (0, 0))   # znak
        znaki[kod] = znak
    return znaki


# ---------------------------------------------------------------------------
# Pomocnicze
# ---------------------------------------------------------------------------

def wygladzenie(t):
    """0..1 -> 0..1, łagodny start i koniec ruchu."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def roznica_katow(a, b):
    """Najkrótsza różnica kątów b - a w stopniach (-180..180)."""
    return (b - a + 180) % 360 - 180


class Napisy:
    """Tekst ASCII bez wygładzania (na pulpicie nie może mieć półprzezroczystych brzegów)."""

    def __init__(self, rozmiar=16):
        self.czcionka = pygame.font.SysFont("consolas", rozmiar, bold=True)
        self.szer = self.czcionka.size("M")[0]
        self.wys = self.czcionka.get_linesize()
        self.cache = {}

    def znak(self, z, kolor):
        klucz = (z, kolor)
        if klucz not in self.cache:
            a = self.czcionka.render(z, False, KOLOR_CIENIA)
            b = self.czcionka.render(z, False, kolor)
            pow = pygame.Surface((a.get_width() + 1, a.get_height() + 1), pygame.SRCALPHA)
            pow.blit(a, (1, 1))
            pow.blit(b, (0, 0))
            self.cache[klucz] = pow
        return self.cache[klucz]

    def pisz(self, ekran, tekst, x, y, kolor=KOLOR_ZNAKOW, srodek=True):
        if srodek:
            x -= len(tekst) * self.szer / 2
            y -= self.wys / 2
        for i, z in enumerate(tekst):
            if z != " ":
                ekran.blit(self.znak(z, kolor), (round(x + i * self.szer), round(y)))
        return pygame.Rect(int(x) - 1, int(y) - 1, len(tekst) * self.szer + 4, self.czcionka.get_height() + 4)


# ---------------------------------------------------------------------------
# Pająk
# ---------------------------------------------------------------------------

class Noga:
    def __init__(self, nazwa, biodro, kolano, stopa):
        s = ROZMIAR_KROPKI
        cx, cy = SRODEK_TULOWIA

        def lok(p):  # kropki z obrazka -> piksele względem środka tułowia
            return ((p[0] - cx) * s, (p[1] - cy) * s)

        self.nazwa = nazwa
        self.biodro = lok(biodro)
        self.dom = lok(stopa)          # gdzie stopa "lubi" stać względem ciała
        k = lok(kolano)
        self.udo = math.dist(self.biodro, k)
        self.golen = math.dist(k, self.dom)
        # w którą stronę wygina się kolano (tak jak na obrazku)
        wx, wy = self.dom[0] - self.biodro[0], self.dom[1] - self.biodro[1]
        kx, ky = k[0] - self.biodro[0], k[1] - self.biodro[1]
        self.strona_kolana = 1 if wx * ky - wy * kx > 0 else -1
        self.stopa = (0.0, 0.0)        # punkt na ekranie, w który noga jest wbita
        self.krok = None               # (skąd, postęp 0..1), kiedy noga jest w powietrzu
        self.bez_ruchu = 0.0


KROPKI_PAJAKA = []             # raz wczytany obrazek (dla małych pająków)


class Pajak:
    def __init__(self, kropki, x, y):
        czesci = [(px, py, do_ktorej_czesci(px, py)) for px, py in kropki]
        self.nogi = {nazwa: Noga(nazwa, *st) for nazwa, st in znajdz_stawy(czesci).items()}
        # sąsiednie nogi nie odrywają się jednocześnie - wychodzi z tego chód naprzemienny
        self.sasiedzi = {}
        for strona, n in self.nogi:
            druga = "P" if strona == "L" else "L"
            self.sasiedzi[(strona, n)] = [k for k in [(strona, n - 1), (strona, n + 1), (druga, n)]
                                          if k in self.nogi]
        self.skala = 1.0
        cx, cy = SRODEK_TULOWIA
        s = ROZMIAR_KROPKI
        # kropki tułowia w pikselach względem jego środka (obracamy je co klatkę)
        self.tulow = [((px - cx) * s, (py - cy) * s) for px, py, c in czesci if c is None]
        self.znaki = {False: zrob_znaki_braille(KOLOR_ZNAKOW), True: zrob_znaki_braille(KOLOR_ZLY)}
        self.pysk = (0.0, (56 - cy) * s - 6)   # przód głowy, względem ciała
        self.kat = 0.0                 # 0 = głowa do góry; w stopniach, przeciwnie do zegara
        self.kat_cel = 0.0
        # noga -> [punkt, skąd, postęp, czy punkt jest na ekranie (a nie względem ciała), czas]
        self.chwyt = {}
        self.postaw(x, y)
        # zasięg pająka od środka tułowia (do ukrywania w kartonie i wychodzenia za ekran)
        self.zasieg = max(math.hypot(*n.dom) for n in self.nogi.values())

    def przesun(self, dx, dy):
        """Przesuwa całego pająka razem z tym, na czym siedzi (nogi nie robią kroków)."""
        self.x, self.y = self.x + dx, self.y + dy
        self.poprz = (self.poprz[0] + dx, self.poprz[1] + dy)
        for noga in self.nogi.values():
            noga.stopa = (noga.stopa[0] + dx, noga.stopa[1] + dy)
            if noga.krok:
                noga.krok = ((noga.krok[0][0] + dx, noga.krok[0][1] + dy), noga.krok[1])
        for wpis in self.chwyt.values():
            wpis[1] = (wpis[1][0] + dx, wpis[1][1] + dy)
            if wpis[3]:
                wpis[0] = (wpis[0][0] + dx, wpis[0][1] + dy)

    def ustaw_skale(self, k, plynnie=False):
        """Zmniejsza albo powiększa całego pająka (w klatce jest mały). `plynnie` - w ruchu:
        stopy zostają tam, gdzie są względem ciała, zamiast wracać na swoje miejsca."""
        if k == self.skala:
            return
        stara = self.skala
        if not hasattr(self, "_baza"):
            self._baza = ({n: (g.biodro, g.dom, g.udo, g.golen) for n, g in self.nogi.items()},
                          self.tulow, self.pysk, self.zasieg)
        nogi, tulow, pysk, zasieg = self._baza
        for n, (biodro, dom, udo, golen) in nogi.items():
            g = self.nogi[n]
            g.biodro, g.dom = (biodro[0] * k, biodro[1] * k), (dom[0] * k, dom[1] * k)
            g.udo, g.golen = udo * k, golen * k
        self.tulow = [(x * k, y * k) for x, y in tulow]
        if k < 0.5:
            # mały pająk: wiele kropek wypada w to samo miejsce - zostaje po jednej
            self.tulow = list({(round(x / ROZMIAR_KROPKI * 1.5), round(y / ROZMIAR_KROPKI * 1.5)): (x, y)
                               for x, y in self.tulow}.values())
        self.pysk = (pysk[0] * k, pysk[1] * k)
        self.zasieg = zasieg * k
        self.skala = k
        self.chwyt = {}
        if plynnie:
            ile = k / stara
            for noga in self.nogi.values():
                noga.stopa = (self.x + (noga.stopa[0] - self.x) * ile, self.y + (noga.stopa[1] - self.y) * ile)
                noga.krok = None
        else:
            self.postaw(self.x, self.y)

    def postaw(self, x, y):
        """Ustawia pająka w miejscu, ze wszystkimi stopami na swoich miejscach."""
        self.x, self.y = x, y
        self.poprz = (x, y)
        self.predkosc = (0.0, 0.0)
        for noga in self.nogi.values():
            noga.stopa = self.na_ekran(noga.dom)
            noga.krok = None

    def chwyc(self, punkty, natychmiast=False):
        """Nogi z `punkty` (noga -> punkt względem ciała) łapią coś i trzymają."""
        for nazwa, punkt in punkty.items():
            noga = self.nogi[nazwa]
            noga.krok = None
            self.chwyt[nazwa] = [punkt, noga.stopa, 1.0 if natychmiast else 0.0, False, 0.35]
            if natychmiast:
                noga.stopa = self.na_ekran(punkt)

    def stuknij(self, nazwa, x, y, powrot=None):
        """Noga szybko stuka w punkt na ekranie (np. w klawisz). Z `powrot` po tylu sekundach
        unosi się i wraca na swoje miejsce; bez - zostaje tam."""
        noga = self.nogi[nazwa]
        noga.krok = None
        self.chwyt[nazwa] = [(x, y), noga.stopa, 0.0, True, 0.07, powrot]

    def na_ekran(self, p):
        """Punkt względem ciała pająka -> punkt na ekranie (z obrotem)."""
        a = math.radians(self.kat)
        c, s = math.cos(a), math.sin(a)
        return (self.x + p[0] * c + p[1] * s, self.y - p[0] * s + p[1] * c)

    def patrz_na(self, tx, ty):
        if math.hypot(tx - self.x, ty - self.y) > 1:
            self.kat_cel = math.degrees(math.atan2(-(tx - self.x), -(ty - self.y)))

    sciany = None          # linie narysowane przez Ciebie - nie wolno przez nie przejść
    zablokowany = False    # True, gdy do celu nie da się dojść

    def idz_do(self, tx, ty, predkosc, dt, obracaj=True):
        """Przesuwa ciało w stronę celu. Zwraca True, gdy doszedł."""
        self.zablokowany = False
        mur = self.sciany if self.skala == 1.0 else None
        naokolo = False
        if mur and mur.linie and mur.przecina((self.x, self.y), (tx, ty)):
            punkt = mur.droga((self.x, self.y), (tx, ty))
            if punkt is None:
                self.zablokowany = True
                if obracaj:
                    self.patrz_na(tx, ty)
                return False
            (tx, ty), naokolo = punkt, True
        dx, dy = tx - self.x, ty - self.y
        dyst = math.hypot(dx, dy)
        if dyst < 0.5:
            return True
        zwolnienie = 1.0
        if obracaj:
            self.patrz_na(tx, ty)
            # najpierw się odwraca, dopiero potem idzie pełnym tempem
            zwolnienie = max(0.05, 1 - abs(roznica_katow(self.kat, self.kat_cel)) / 70)
        krok = min(dyst, predkosc * dt * zwolnienie)
        nx_, ny_ = self.x + dx / dyst * krok, self.y + dy / dyst * krok
        if mur and mur.linie and mur.przecina((self.x, self.y), (nx_, ny_)):
            return False
        self.x, self.y = nx_, ny_
        return krok >= dyst and not naokolo

    def trafiony(self, x, y):
        """Czy punkt (np. kliknięcie) trafia w tułów pająka."""
        return math.hypot(x - self.x, y - self.y) < max(45, 75 * self.skala)

    def aktualizuj(self, dt):
        """Obrót ciała i stawianie nóg - wołać raz na klatkę, po przesunięciu ciała."""
        vx = (self.x - self.poprz[0]) / dt
        vy = (self.y - self.poprz[1]) / dt
        # wygładzona prędkość (żeby nogi nie wariowały od pojedynczych szarpnięć)
        self.predkosc = (self.predkosc[0] * 0.8 + vx * 0.2, self.predkosc[1] * 0.8 + vy * 0.2)
        self.poprz = (self.x, self.y)
        obrot = roznica_katow(self.kat, self.kat_cel) * min(1.0, dt * 8)
        self.kat += max(-MAX_OBROT * dt, min(MAX_OBROT * dt, obrot))

        szybkosc = math.hypot(*self.predkosc)
        czas_kroku = max(0.07, min(0.16, PROG_KROKU / max(szybkosc, 1) * 0.55))
        w_powietrzu = sum(1 for n in self.nogi.values() if n.krok)

        for noga in self.nogi.values():
            if noga.nazwa in self.chwyt:
                # ta noga coś trzyma (albo w coś stuka) - nie chodzi
                wpis = self.chwyt[noga.nazwa]
                punkt, skad, t, ekranowy, czas = wpis[:5]
                t = min(1.0, t + dt / czas)
                wpis[2] = t
                cel = punkt if ekranowy else self.na_ekran(punkt)
                e = wygladzenie(t)
                noga.stopa = (skad[0] + (cel[0] - skad[0]) * e, skad[1] + (cel[1] - skad[1]) * e)
                if len(wpis) > 5 and wpis[5] is not None and t >= 1:
                    wpis[5] -= dt
                    if wpis[5] <= 0:           # stuknął - noga wraca na swoje miejsce
                        del self.chwyt[noga.nazwa]
                        noga.krok = (noga.stopa, 0.0)
                        noga.bez_ruchu = 0.0
                continue
            dom = self.na_ekran(noga.dom)
            cel = (dom[0] + self.predkosc[0] * WYPRZEDZENIE, dom[1] + self.predkosc[1] * WYPRZEDZENIE)
            if noga.krok:
                skad, t = noga.krok
                t += dt / czas_kroku
                if t >= 1:
                    noga.stopa, noga.krok = cel, None   # przyczepiona w nowym miejscu
                else:
                    e = wygladzenie(t)
                    noga.stopa = (skad[0] + (cel[0] - skad[0]) * e, skad[1] + (cel[1] - skad[1]) * e)
                    noga.krok = (skad, t)
                continue
            noga.bez_ruchu += dt
            odl = math.dist(noga.stopa, cel)
            sasiedzi_stoja = not any(self.nogi[s].krok for s in self.sasiedzi[noga.nazwa])
            prog = PROG_KROKU * self.skala
            zwykly = odl > prog and sasiedzi_stoja and w_powietrzu < 4
            awaryjny = odl > prog * 2.5 and w_powietrzu < 5   # ciało uciekło za daleko
            poprawka = szybkosc < 5 and odl > 10 and noga.bez_ruchu > 0.3 and sasiedzi_stoja
            if zwykly or awaryjny or poprawka:
                noga.krok = (noga.stopa, 0.0)
                noga.bez_ruchu = 0.0
                w_powietrzu += 1

    def _rysuj_malenkiego(self, ekran, odnoza, kolor):
        """W tak małej skali kropki zlewają się w plamę - zamiast nich cienkie nogi i dwa kółka."""
        obrys = pygame.Rect(int(self.x), int(self.y), 1, 1)
        for gr, k in ((3, KOLOR_CIENIA), (1, kolor)):
            for punkty in odnoza:
                obrys.union_ip(pygame.draw.lines(ekran, k, False, punkty, gr))
        dlugosc = abs(self.pysk[1])
        for odl, r in ((-0.75, 0.42), (0.35, 0.62)):              # głowa i odwłok
            srodek = self.na_ekran((0, dlugosc * odl))
            pygame.draw.circle(ekran, KOLOR_CIENIA, srodek, max(2, dlugosc * r + 1.5))
            obrys.union_ip(pygame.draw.circle(ekran, kolor, srodek, max(1, dlugosc * r)))
        return obrys.inflate(8, 8)

    def rysuj(self, ekran, zly=False):
        """Składa pająka ze znaków braille'a na siatce ekranu i je rysuje."""
        s = ROZMIAR_KROPKI
        komorki = {}   # (kolumna, wiersz) znaku -> bity kropek

        def kropka(x, y):
            gx, gy = int(x // s), int(y // s)
            klucz = (gx // 2, gy // 4)
            komorki[klucz] = komorki.get(klucz, 0) | BIT_KROPKI[(gx % 2, gy % 4)]

        def linia(a, b, grubosc):
            dl = math.hypot(b[0] - a[0], b[1] - a[1])
            if dl < 0.01:
                return
            n = int(dl / (s * 0.7)) + 1
            nx, ny = -(b[1] - a[1]) / dl * s, (b[0] - a[0]) / dl * s   # prostopadle, o 1 kropkę
            for i in range(n + 1):
                x = a[0] + (b[0] - a[0]) * i / n
                y = a[1] + (b[1] - a[1]) * i / n
                kropka(x, y)
                if grubosc > 1:
                    kropka(x + nx, y + ny)

        # nogi: udo i goleń, kolano z kinematyki odwrotnej
        odnoza = []
        for noga in self.nogi.values():
            b = self.na_ekran(noga.biodro)
            dx, dy = noga.stopa[0] - b[0], noga.stopa[1] - b[1]
            d = math.hypot(dx, dy)
            ux, uy = (dx / d, dy / d) if d > 0.01 else (0.0, -1.0)
            a, g = noga.udo, noga.golen
            d = max(abs(a - g) + 1, min(a + g - 0.5, d))
            kat = math.acos(max(-1.0, min(1.0, (a * a + d * d - g * g) / (2 * a * d)))) * noga.strona_kolana
            c, sn = math.cos(kat), math.sin(kat)
            kolano = (b[0] + a * (ux * c - uy * sn), b[1] + a * (ux * sn + uy * c))
            stopa = (b[0] + ux * d, b[1] + uy * d)
            if self.skala < 0.25:
                odnoza.append((b, kolano, stopa))
                continue
            linia(b, kolano, 2 if self.skala > 0.6 else 1)       # udo grubsze, jak na obrazku
            linia(kolano, stopa, 1)

        if odnoza:
            return self._rysuj_malenkiego(ekran, odnoza, KOLOR_ZLY if zly else KOLOR_ZNAKOW)

        # tułów z obrazka, obrócony w stronę, w którą idzie
        r = math.radians(self.kat)
        c, sn = math.cos(r), math.sin(r)
        for x, y in self.tulow:
            kropka(self.x + x * c + y * sn, self.y - x * sn + y * c)

        if not komorki:
            return None
        kxs = [k[0] for k in komorki]
        kys = [k[1] for k in komorki]
        obrys = pygame.Rect(min(kxs) * 2 * s, min(kys) * 4 * s,
                            (max(kxs) - min(kxs) + 1) * 2 * s + 2, (max(kys) - min(kys) + 1) * 4 * s + 2)
        znaki = self.znaki[zly]
        if znaki:
            for (kx, ky), kod in komorki.items():
                ekran.blit(znaki[kod], (kx * 2 * s, ky * 4 * s))
        else:
            # awaryjnie (brak czcionki z braille'em): same kropki
            kolor = KOLOR_ZLY if zly else KOLOR_ZNAKOW
            for (kx, ky), kod in komorki.items():
                for (bx, by), bit in BIT_KROPKI.items():
                    if kod & bit:
                        pygame.draw.rect(ekran, kolor, ((kx * 2 + bx) * s, (ky * 4 + by) * s, 2, 2))
        return obrys


# ---------------------------------------------------------------------------
# Okno PowerShella (rysowane), w którym polecenia wykonują się naprawdę
# ---------------------------------------------------------------------------

def katalog_domowy():
    return os.path.expanduser("~")


def folder_pulpitu():
    """Prawdziwy folder pulpitu (może być np. w OneDrive)."""
    if sys.platform == "win32":
        bufor = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, bufor) == 0 and bufor.value:
            return bufor.value
    return os.path.join(katalog_domowy(), "Desktop")


def uruchom_powershell(polecenie, katalog):
    """Wykonuje polecenie w prawdziwym PowerShellu. Zwraca (linie wyniku, nowy katalog)."""
    # wynik po angielsku, nawet na polskim Windowsie
    skrypt = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
              "[Threading.Thread]::CurrentThread.CurrentCulture = 'en-US'; "
              "[Threading.Thread]::CurrentThread.CurrentUICulture = 'en-US'; " + polecenie
              + "; '@@KATALOG@@' + (Get-Location).Path")
    try:
        wynik = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", skrypt],
            cwd=katalog, capture_output=True, timeout=30,
            creationflags=0x08000000 if sys.platform == "win32" else 0)   # bez czarnego okienka
        tekst = (wynik.stdout + wynik.stderr).decode("utf-8", "replace")
    except Exception as blad:
        return [str(blad)], katalog
    linie, nowy = [], katalog
    for linia in tekst.replace("\r", "").split("\n"):
        if linia.startswith("@@KATALOG@@"):
            nowy = linia[len("@@KATALOG@@"):].strip() or katalog
        elif not (linia.strip() == "" and linie and linie[-1].strip() == ""):
            linie.append(linia.expandtabs().rstrip())
    while linie and not linie[0].strip():
        linie.pop(0)
    while linie and not linie[-1].strip():
        linie.pop()
    if linie:
        linie = [""] + linie + [""]
    return linie, nowy


# Kolory Windows Terminal (schemat "Campbell") i kolorowanie poleceń jak w PowerShellu (PSReadLine)
WT_TLO = (12, 12, 12)
WT_TEKST = (204, 204, 204)
WT_PASEK = (32, 32, 32)
PS_KOLORY = {"polecenie": (249, 241, 165), "parametr": (118, 118, 118), "operator": (118, 118, 118),
             "tekst": (58, 150, 221), "zmienna": (22, 198, 12), "liczba": (242, 242, 242)}
BANER_PS = ["Windows PowerShell", "Copyright (C) Microsoft Corporation. All rights reserved.", "",
            "Install the latest PowerShell for new features and improvements! https://aka.ms/PSWindows", ""]


def sciezka_czcionki(*pliki):
    folder = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for plik in pliki:
        if os.path.isfile(os.path.join(folder, plik)):
            return os.path.join(folder, plik)
    return None


def czcionka(pliki, rozmiar, zapas="arial"):
    sciezka = sciezka_czcionki(*pliki)
    return pygame.font.Font(sciezka, rozmiar) if sciezka else pygame.font.SysFont(zapas, rozmiar)


def koloruj_polecenie(tekst):
    """Kolor każdego znaku polecenia: nazwy poleceń żółte, parametry szare, teksty niebieskie..."""
    kolory = [WT_TEKST] * len(tekst)
    n, i = len(tekst), 0
    polecenie = True                   # czy następne słowo to nazwa polecenia
    while i < n:
        z = tekst[i]
        if z.isspace():
            i += 1
        elif z in "'\"":
            j = tekst.find(z, i + 1)
            j = n if j < 0 else j + 1
            kolory[i:j] = [PS_KOLORY["tekst"]] * (j - i)
            i, polecenie = j, False
        elif z == "$":
            j = i + 1
            while j < n and (tekst[j].isalnum() or tekst[j] in "_:"):
                j += 1
            kolory[i:j] = [PS_KOLORY["zmienna"]] * (j - i)
            i, polecenie = j, False
        elif z in "|;":
            kolory[i] = PS_KOLORY["operator"]
            i, polecenie = i + 1, True
        elif z in "({":
            i, polecenie = i + 1, True
        elif z == "[":
            glebokosc, j = 0, i
            while j < n:
                glebokosc += {"[": 1, "]": -1}.get(tekst[j], 0)
                j += 1
                if glebokosc == 0:
                    break
            i, polecenie = j, False
        elif z in ")}],":
            i += 1
        else:
            j = i
            while j < n and not tekst[j].isspace() and tekst[j] not in "|;(){}[]'\"$,":
                j += 1
            slowo = tekst[i:j]
            if slowo[0].isdigit():
                for k in range(i, j):
                    kolory[k] = PS_KOLORY["liczba"] if tekst[k].isdigit() else PS_KOLORY["operator"]
            elif slowo.startswith("-") and len(slowo) > 1:
                kolory[i:j] = [PS_KOLORY["parametr"]] * (j - i)
            elif slowo in ("*", "+", "-", "=", "%", ".."):
                kolory[i:j] = [PS_KOLORY["operator"]] * (j - i)
            elif polecenie and not slowo.startswith("."):
                kolory[i:j] = [PS_KOLORY["polecenie"]] * (j - i)
            i, polecenie = j, False
    return kolory


class OknoPowerShell:
    """Windows Terminal z Windows PowerShell, jak w Windows 11 - rysowany,
    ale wpisane polecenia wykonuje prawdziwy PowerShell."""

    BELKA = 40         # pasek z kartą i przyciskami okna
    MARGINES = 8       # odstęp tekstu od brzegu, jak w Windows Terminal

    def __init__(self, katalog, monitor=None):
        self.czcionka = czcionka(["CascadiaMono.ttf", "consola.ttf"], 16, "consolas")
        self.ui = czcionka(["segoeui.ttf"], 12, "segoeui")
        ikony = sciezka_czcionki("SegoeIcons.ttf", "segmdl2.ttf")
        self.ikony = pygame.font.Font(ikony, 10) if ikony else None
        self.cw = self.czcionka.size("M")[0]
        self.lh = self.czcionka.get_linesize()
        mw, mh = (monitor.w, monitor.h) if monitor else (1920, 1080)
        # domyślnie 120 x 30 znaków, jak Windows Terminal - chyba że monitor jest mniejszy
        self.KOLUMNY = max(60, min(120, int((mw * 0.85 - 2 * self.MARGINES - 16) // self.cw)))
        self.WIERSZE = max(12, min(30, int((mh * 0.62 - self.BELKA - 2 * self.MARGINES) // self.lh)))
        self.szer = self.KOLUMNY * self.cw + 2 * self.MARGINES + 16     # 16 = pasek przewijania
        self.wys = self.BELKA + self.WIERSZE * self.lh + 2 * self.MARGINES
        self.x = self.y = 0.0
        self.katalog = katalog
        self.linie = list(BANER_PS)
        self.kolory = {}               # numer linii z poleceniem -> kolory jej znaków
        self.wpisane = ""
        self.watek = None
        self.wynik = None
        self.czas = 0.0
        self.zamykanie = None          # postęp zamykania 0..1
        self.pojawianie = None         # postęp pojawiania się 0..1
        self.bez_x = False             # pająk wyrwał przycisk X
        self.x_czerwony = False        # X kliknięty (czerwony)
        self.bez_min = False           # pająk wyrwał przycisk pomniejszania
        self.bez_max = False           # ...i powiększania
        self._cache = {}

    def prompt(self):
        return "PS " + self.katalog + "> "

    def przycisk_min(self):
        return (self.x + self.szer - 115, self.y + 16)

    def przycisk_max(self):
        return (self.x + self.szer - 69, self.y + 16)

    def rect_x(self):
        return pygame.Rect(round(self.x + self.szer - 47), round(self.y + 1), 46, 31)

    def rect_max(self):
        return self.rect_x().move(-46, 0)

    def przycisk_x(self):
        return (self.x + self.szer - 23, self.y + 16)

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.szer, self.wys)

    def zajete(self):
        return self.watek is not None

    def _wiersze(self):
        """Wiersze widoczne w oknie: (tekst, kolory, numer linii). Za długie linie się zawijają."""
        linie = [(linia, self.kolory.get(nr)) for nr, linia in enumerate(self.linie)]
        if not self.zajete():
            p = self.prompt()
            linie.append((p + self.wpisane, [WT_TEKST] * len(p) + koloruj_polecenie(self.wpisane)))
        wiersze = []
        for nr, (linia, kolory) in enumerate(linie):
            kolory = ((kolory or []) + [WT_TEKST] * len(linia))[:len(linia)]
            for i in range(0, max(len(linia), 1), self.KOLUMNY):
                wiersze.append((linia[i:i + self.KOLUMNY], kolory[i:i + self.KOLUMNY], nr))
        return wiersze[-self.WIERSZE:]

    def widoczne(self):
        return [w[0] for w in self._wiersze()]

    def ustaw_linie(self, nr, tekst):
        self.linie[nr] = tekst

    def pozycja_wiersza(self, i):
        return self.y + self.BELKA + self.MARGINES + i * self.lh

    def _miejsce_kursora(self, wiersze):
        i = len(wiersze) - 1
        kol = len(wiersze[-1][0]) if wiersze else 0
        if kol >= self.KOLUMNY:            # kursor przeskakuje do nowej linii
            kol, i = 0, i + 1
        return kol, i

    def kursor(self):
        """Gdzie na ekranie jest kursor (tam pająk stuka nogą)."""
        kol, i = self._miejsce_kursora(self._wiersze())
        return (self.x + self.MARGINES + kol * self.cw, self.pozycja_wiersza(i) + self.lh * 0.75)

    def koniec_linii(self, nr):
        """Środek ostatniego znaku linii nr na ekranie (tam pająk gryzie) albo None."""
        wiersze = self._wiersze()
        for i in range(len(wiersze) - 1, -1, -1):
            tekst, _, n = wiersze[i]
            if n == nr:
                return (self.x + self.MARGINES + (len(tekst) - 0.5) * self.cw, self.pozycja_wiersza(i) + self.lh / 2)
        return None

    def wiersz_z(self, tekst):
        """Pozycja y wiersza zawierającego tekst (np. nazwę pliku)."""
        wiersze = self._wiersze()
        for i in range(len(wiersze) - 1, -1, -1):
            if tekst in wiersze[i][0]:
                return self.pozycja_wiersza(i) + self.lh / 2
        return self.kursor()[1]

    ostatnie = ""

    def wpisz(self, znak):
        self.wpisane += znak
        self.czas = 0.0                    # przy pisaniu kursor nie miga

    def klawisz(self, nazwa, uzupelnienie=None):
        self.wpisane = zmien_wpisane(self.wpisane, nazwa, uzupelnienie, self.ostatnie)
        self.czas = 0.0

    def enter(self):
        polecenie = self.wpisane
        self.ostatnie = polecenie
        p = self.prompt()
        self.kolory[len(self.linie)] = [WT_TEKST] * len(p) + koloruj_polecenie(polecenie)
        self.linie.append(p + polecenie)
        self.wpisane = ""
        self.wynik = None
        self.watek = threading.Thread(target=self._wykonaj, args=(polecenie, self.katalog), daemon=True)
        self.watek.start()

    def _wykonaj(self, polecenie, katalog):
        self.wynik = uruchom_powershell(polecenie, katalog)

    def gotowe(self):
        """True, kiedy polecenie się wykonało (wynik jest już w oknie)."""
        if self.watek is None:
            return True
        if self.wynik is None:
            return False
        linie, self.katalog = self.wynik
        self.linie += [linia[:self.KOLUMNY] for linia in linie]
        self.watek = None
        return True

    def rysuj(self, ekran, dt):
        self.czas += dt
        r = self.rect()
        skala = 1.0
        if self.zamykanie is not None:
            skala = 1 - wygladzenie(self.zamykanie)
        elif self.pojawianie is not None:
            self.pojawianie = min(1.0, self.pojawianie + dt / 0.2)
            skala = 0.9 + 0.1 * wygladzenie(self.pojawianie)
            if self.pojawianie >= 1:
                self.pojawianie = None
        if skala < 0.999:
            if skala <= 0.02:
                return None
            pow = pygame.Surface((self.szer, self.wys))
            pow.fill(KLUCZ)
            pow.set_colorkey(KLUCZ)        # zaokrąglone rogi zostają przezroczyste
            self._rysuj_na(pow, pygame.Rect(0, 0, self.szer, self.wys))
            pow = pygame.transform.scale(pow, (max(1, int(self.szer * skala)), max(1, int(self.wys * skala))))
            return ekran.blit(pow, pow.get_rect(center=r.center))
        self._rysuj_na(ekran, r)
        return r

    def _glif(self, ekran, znak, cx, cy, kolor, tlo):
        """Ikonka z czcionki Windows (Segoe Fluent Icons): X, kwadrat, kreska, plus, strzałka."""
        if self.ikony:
            g = self.ikony.render(znak, True, kolor, tlo)
            ekran.blit(g, g.get_rect(center=(round(cx), round(cy))))
            return
        cx, cy = round(cx), round(cy)
        if znak in ("\uE8BB", "\uE711"):
            pygame.draw.line(ekran, kolor, (cx - 5, cy - 5), (cx + 5, cy + 5))
            pygame.draw.line(ekran, kolor, (cx - 5, cy + 5), (cx + 5, cy - 5))
        elif znak == "\uE922":
            pygame.draw.rect(ekran, kolor, (cx - 5, cy - 5, 10, 10), 1)
        elif znak == "\uE921":
            pygame.draw.line(ekran, kolor, (cx - 5, cy), (cx + 5, cy))
        elif znak == "\uE710":
            pygame.draw.line(ekran, kolor, (cx - 5, cy), (cx + 5, cy))
            pygame.draw.line(ekran, kolor, (cx, cy - 5), (cx, cy + 5))
        else:
            pygame.draw.lines(ekran, kolor, False, [(cx - 4, cy - 2), (cx, cy + 2), (cx + 4, cy - 2)])

    def _render_wiersza(self, tekst, kolory):
        klucz = (tekst, tuple(kolory))
        if klucz not in self._cache:
            if len(self._cache) > 400:
                self._cache.clear()
            kawalki, i = [], 0
            while i < len(tekst):
                j = i
                while j < len(tekst) and kolory[j] == kolory[i]:
                    j += 1
                if tekst[i:j].strip():
                    kawalki.append((i, self.czcionka.render(tekst[i:j], True, kolory[i], WT_TLO)))
                i = j
            self._cache[klucz] = kawalki
        return self._cache[klucz]

    def _rysuj_na(self, ekran, r):
        B = self.BELKA
        bialy = (255, 255, 255)
        # ramka z zaokrąglonymi rogami, pasek kart, tło terminala
        pygame.draw.rect(ekran, (70, 70, 70), r, border_radius=8)
        pygame.draw.rect(ekran, WT_PASEK, r.inflate(-2, -2), border_radius=7)
        pygame.draw.rect(ekran, WT_TLO, (r.x + 1, r.y + B, r.w - 2, r.h - B - 1),
                         border_bottom_left_radius=7, border_bottom_right_radius=7)
        # karta "Windows PowerShell"
        karta = pygame.Rect(r.x + 8, r.y + 8, 240, B - 8)
        pygame.draw.rect(ekran, WT_TLO, karta, border_top_left_radius=8, border_top_right_radius=8)
        ix, iy = karta.x + 12, karta.centery - 8
        pygame.draw.rect(ekran, (28, 96, 180), (ix, iy, 16, 16), border_radius=3)
        pygame.draw.lines(ekran, bialy, False, [(ix + 4, iy + 4), (ix + 8, iy + 8), (ix + 4, iy + 12)], 2)
        pygame.draw.line(ekran, bialy, (ix + 9, iy + 12), (ix + 13, iy + 12), 2)
        tytul = self.ui.render("Windows PowerShell", True, bialy, WT_TLO)
        ekran.blit(tytul, (karta.x + 36, karta.centery - tytul.get_height() // 2))
        self._glif(ekran, "\uE711", karta.right - 18, karta.centery, (210, 210, 210), WT_TLO)
        self._glif(ekran, "\uE710", karta.right + 22, karta.centery, (230, 230, 230), WT_PASEK)
        self._glif(ekran, "\uE70D", karta.right + 56, karta.centery, (230, 230, 230), WT_PASEK)
        # przyciski okna: _  □  X
        if self.bez_min:
            for dx_, dy_ in ((-6, -2), (5, 4), (-1, 5), (6, -5)):
                pygame.draw.rect(ekran, (150, 150, 150), (r.right - 115 + dx_, r.y + 16 + dy_, 2, 2))
        else:
            self._glif(ekran, "\uE921", r.right - 115, r.y + 16, bialy, WT_PASEK)
        if self.bez_max:
            for dx_, dy_ in ((-5, -3), (4, 5), (-3, 4), (6, -2)):
                pygame.draw.rect(ekran, (150, 150, 150), (r.right - 69 + dx_, r.y + 16 + dy_, 2, 2))
        else:
            self._glif(ekran, "\uE922", r.right - 69, r.y + 16, bialy, WT_PASEK)
        cx, cy = r.right - 23, r.y + 16
        if self.bez_x:
            # X wyrwany - zostały strzępy
            for dx_, dy_ in ((-6, -4), (5, 3), (-2, 6), (6, -6)):
                pygame.draw.rect(ekran, (150, 150, 150), (cx + dx_, cy + dy_, 2, 2))
        else:
            tlo = WT_PASEK
            if self.x_czerwony:
                tlo = (196, 43, 28)
                pygame.draw.rect(ekran, tlo, (r.right - 47, r.y + 1, 46, 31), border_top_right_radius=7)
            self._glif(ekran, "\uE8BB", cx, cy, bialy, tlo)
        # tekst
        wiersze = self._wiersze()
        for i, (tekst, kolory, _) in enumerate(wiersze):
            y = r.y + B + self.MARGINES + i * self.lh
            for start, pow in self._render_wiersza(tekst, kolory):
                ekran.blit(pow, (r.x + self.MARGINES + start * self.cw, y))
        # kursor - pionowa kreska, miga
        if not self.zajete() and self.czas % 1.06 < 0.53:
            kol, i = self._miejsce_kursora(wiersze)
            if i < self.WIERSZE:
                x = r.x + self.MARGINES + kol * self.cw
                y = r.y + B + self.MARGINES + i * self.lh
                pygame.draw.line(ekran, WT_TEKST, (x, y + 1), (x, y + self.lh - 2))


# Windows Terminal (zmierzone na tym komputerze przy 100% skali; po otwarciu okna liczone na nowo)
WT_KOMORKA = (9, 19)          # rozmiar jednego znaku
WT_NADMIAR = (33, 57)         # o ile wnętrze okna jest większe niż same znaki (marginesy, karty, suwak)
WT_ODSTEP = (8, 48)           # gdzie zaczyna się tekst względem wnętrza okna
OTWARTE_KONSOLE = []          # prawdziwe okna otwarte przez pająka (zamykamy je przy wyjściu)
DZIENNIK_ETAPOW = None        # do testów: lista, do której trafiają kolejne etapy sceny


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def procesy(nazwa):
    """Numery (PID) działających procesów o tej nazwie, np. powershell.exe."""
    W = ctypes.wintypes

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                    ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", W.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    zdjecie = ctypes.c_void_p(k.CreateToolhelp32Snapshot(0x2, 0))
    wynik = set()
    pe = PE()
    pe.dwSize = ctypes.sizeof(pe)
    ok = k.Process32FirstW(zdjecie, ctypes.byref(pe))
    while ok:
        if pe.szExeFile.lower() == nazwa:
            wynik.add(pe.th32ProcessID)
        ok = k.Process32NextW(zdjecie, ctypes.byref(pe))
    k.CloseHandle(zdjecie)
    return wynik


def okna_klasy(klasa):
    """Widoczne okna danej klasy (np. okna Windows Terminal)."""
    u = ctypes.windll.user32
    wynik = []
    WYLICZ = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)

    def sprawdz(h, _):
        b = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(ctypes.c_void_p(h), b, 64)
        if b.value == klasa and u.IsWindowVisible(ctypes.c_void_p(h)):
            wynik.append(h)
        return True
    u.EnumWindows(WYLICZ(sprawdz), None)
    return wynik


class PrawdziwyPowerShell:
    """Prawdziwe okno Windows PowerShell w Windows Terminal. Pająk ciągnie je po ekranie, wpisuje
    polecenia prosto do konsoli (nie przez klawiaturę - nic nie trafia do innych okien),
    a potem zjada litery z ekranu. Ma te same metody co rysowane OknoPowerShell."""

    prawdziwy = True

    def __init__(self, katalog, monitor=None):
        mw, mh = (monitor.w, monitor.h) if monitor else (1920, 1080)
        self.cw, self.lh = WT_KOMORKA
        self.KOLUMNY = max(70, min(110, int((mw * 0.8 - WT_NADMIAR[0]) // self.cw)))
        self.WIERSZE = max(14, min(28, int((mh * 0.6 - WT_NADMIAR[1]) // self.lh)))
        self.ramka = (7, 0, 7, 7)          # niewidoczne brzegi okna (Windows 11 ma je dookoła)
        self.wnetrze = (1, 0)              # wnętrze okna względem widocznej ramki
        self.odstep = WT_ODSTEP
        self.szer = self.KOLUMNY * self.cw + WT_NADMIAR[0] + 2
        self.wys = self.WIERSZE * self.lh + WT_NADMIAR[1] + 1
        self.x = self.y = 0.0
        self.katalog = katalog
        self.linie = []                    # wynik poleceń (tylko to, co da się zjeść)
        self._wiersz = {}                  # numer linii -> wiersz w konsoli
        self.wpisane = ""
        self.zamykanie = None
        self.pojawianie = None
        self.bez_x = False
        self.x_czerwony = False
        self.bez_min = False
        self.bez_max = False
        self.gotowy = False                # okno jest, a PowerShell czeka na polecenie
        self.blad = False                  # nie udało się (pająk weźmie wtedy rysowane okno)
        self.zniknal = False               # ktoś zamknął okno
        self.przesuniety = False           # ktoś przesunął okno myszką
        self.hwnd = None
        self._proces = None
        self._stan = None
        self._kolejka = []
        self._blokada = threading.Lock()
        self._uruchomione = False
        self._ustawione = None
        self._ustawione_t = 0.0
        self._czeka = None
        self._stabilny = None
        self._stabilny_t = 0.0
        self._kolor_paska = (46, 46, 46)
        self._kolor_t = 0.0
        self._koniec = False
        OTWARTE_KONSOLE.append(self)

    # ---------- uruchamianie i rozmowa z konsolą (w osobnym wątku) ----------
    def _uruchom(self):
        u = ctypes.windll.user32
        try:
            przed_okna = set(okna_klasy("CASCADIA_HOSTING_WINDOW_CLASS"))
            przed_ps = procesy("powershell.exe")
            # angielski (daty, błędy) i zwykły napis na start, jak w prawdziwym PowerShellu
            skrypt = ("$c = [Globalization.CultureInfo]'en-US'; "
                      "[Globalization.CultureInfo]::DefaultThreadCurrentCulture = $c; "
                      "[Globalization.CultureInfo]::DefaultThreadCurrentUICulture = $c; "
                      "[Threading.Thread]::CurrentThread.CurrentCulture = $c; "
                      "[Threading.Thread]::CurrentThread.CurrentUICulture = $c; "
                      "Write-Host ('Windows PowerShell ' + $PSVersionTable.PSVersion.Major + '.' + "
                      "$PSVersionTable.PSVersion.Minor); "
                      "Write-Host 'Copyright (C) Microsoft Corporation. All rights reserved.'; Write-Host ''")
            kod = base64.b64encode(skrypt.encode("utf-16-le")).decode()
            rx = int(self.x - self.ramka[0] + PRZESUNIECIE[0])
            ry = int(self.y - self.ramka[1] + PRZESUNIECIE[1])
            subprocess.Popen(["wt.exe", "-w", "new", "--pos", f"{rx},{ry}",
                              "--size", f"{self.KOLUMNY},{self.WIERSZE}", "--title", "Windows PowerShell",
                              "-d", self.katalog, "powershell.exe", "-NoExit", "-EncodedCommand", kod],
                             creationflags=0x08000000)
            okno, pid, koniec = None, None, time.time() + 12
            while time.time() < koniec and not (okno and pid):
                time.sleep(0.1)
                if not okno:
                    nowe = [h for h in okna_klasy("CASCADIA_HOSTING_WINDOW_CLASS") if h not in przed_okna]
                    okno = nowe[0] if nowe else None
                if not pid:
                    nowe = procesy("powershell.exe") - przed_ps
                    pid = max(nowe) if nowe else None
            if not (okno and pid):
                raise RuntimeError("no window")
            self.hwnd = okno
            if self._koniec:                   # zamknięte, zanim się otworzyło
                u.PostMessageW(ctypes.c_void_p(okno), 0x10, 0, 0)
                return
            self._mierz()
            self._proces = subprocess.Popen([sys.executable, PROGRAM, "--console-helper", str(pid)],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=0x8)
            if not json.loads(self._proces.stdout.readline() or b"{}").get("ok"):
                raise RuntimeError("no console")
            while not self._koniec:
                with self._blokada:
                    do_wyslania, self._kolejka = self._kolejka, []
                for d in do_wyslania:
                    self._wyslij(d)
                self._wyslij({"k": "stan"})
                stan = json.loads(self._proces.stdout.readline())
                stan["t"] = time.time()
                self._stan = stan
                if stan["w"] and stan["h"]:
                    self._mierz(stan["w"], stan["h"])
                if not self.gotowy and self._na_prompcie(stan):
                    self.gotowy = True
                time.sleep(0.04)
        except Exception:
            if self._koniec:
                return
            time.sleep(0.5)
            if self.hwnd and not u.IsWindow(ctypes.c_void_p(self.hwnd)):
                self.zniknal = True
            else:
                self.blad = True

    def _wyslij(self, d):
        self._proces.stdin.write((json.dumps(d) + "\n").encode("utf-8"))
        self._proces.stdin.flush()

    def _wyslij_pozniej(self, d):
        with self._blokada:
            self._kolejka.append(d)

    def _mierz(self, kolumny=None, wiersze=None):
        """Gdzie dokładnie jest ramka, wnętrze i tekst okna (zależy od ustawień Windows Terminal)."""
        u = ctypes.windll.user32
        h = ctypes.c_void_p(self.hwnd)
        r, e, c = RECT(), RECT(), RECT()
        pt = ctypes.wintypes.POINT(0, 0)
        u.GetWindowRect(h, ctypes.byref(r))
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(e), ctypes.sizeof(e)) != 0:
            e = r
        u.GetClientRect(h, ctypes.byref(c))
        u.ClientToScreen(h, ctypes.byref(pt))
        self.ramka = (e.left - r.left, e.top - r.top, r.right - e.right, r.bottom - e.bottom)
        self.wnetrze = (pt.x - e.left, pt.y - e.top)
        self.szer, self.wys = e.right - e.left, e.bottom - e.top
        try:
            k = (u.GetDpiForWindow(h) or 96) / 96
        except Exception:
            k = 1.0
        self.odstep = (round(WT_ODSTEP[0] * k), round(WT_ODSTEP[1] * k))
        if kolumny and wiersze:
            cw = (c.right - WT_NADMIAR[0] * k) / kolumny
            lh = (c.bottom - WT_NADMIAR[1] * k) / wiersze
            if 4 < cw < 40 and 8 < lh < 60:
                self.cw, self.lh = cw, lh

    @staticmethod
    def _na_prompcie(stan):
        """Czy PowerShell czeka na polecenie (kursor stoi zaraz za "PS C:\\...> ")."""
        rows, ky = stan["rows"], stan["ky"]
        if not 0 <= ky < len(rows):
            return None
        linia = (rows[ky] + " " * stan["w"])[:stan["kx"]]
        return re.match(r"^PS (.+)> $", linia)

    # ---------- to samo co w rysowanym oknie ----------
    def _tekst(self):
        """Lewy górny róg tekstu w oknie (współrzędne sceny)."""
        return (self.x + self.wnetrze[0] + self.odstep[0], self.y + self.wnetrze[1] + self.odstep[1])

    def prompt(self):
        return "PS " + self.katalog + "> "

    def przycisk_min(self):
        return (self.x + self.szer - 116, self.y + 20)

    def przycisk_max(self):
        return (self.x + self.szer - 70, self.y + 20)

    def rect_max(self):
        return pygame.Rect(round(self.x + self.szer - 93), round(self.y + 1), 46, 39)

    def rect_min(self):
        return pygame.Rect(round(self.x + self.szer - 139), round(self.y + 1), 46, 39)

    def przycisk_x(self):
        return (self.x + self.szer - 24, self.y + 20)

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.szer, self.wys)

    def rect_x(self):
        return pygame.Rect(round(self.x + self.szer - 47), round(self.y + 1), 46, 39)

    def zajete(self):
        return self._czeka is not None

    def kursor(self):
        tx, ty = self._tekst()
        st = self._stan
        kol, wie = (st["kx"], st["ky"]) if st else (len(self.prompt()) + len(self.wpisane), 3)
        return (tx + kol * self.cw, ty + wie * self.lh + self.lh * 0.75)

    def koniec_linii(self, nr):
        st = self._stan
        if nr not in self._wiersz or not st:
            return None
        wie = self._wiersz[nr] - st["top"]
        if not 0 <= wie < st["h"]:
            return None
        tx, ty = self._tekst()
        return (tx + (len(self.linie[nr]) - 0.5) * self.cw, ty + wie * self.lh + self.lh / 2)

    def ustaw_linie(self, nr, tekst):
        stary = self.linie[nr]
        if nr in self._wiersz and len(tekst) < len(stary):
            # zjedzone litery naprawdę znikają z okna PowerShella
            self._wyslij_pozniej({"k": "zmaz", "y": self._wiersz[nr], "x": len(tekst), "n": len(stary) - len(tekst)})
        self.linie[nr] = tekst

    def wiersz_z(self, tekst):
        st = self._stan
        if st:
            _, ty = self._tekst()
            for i in range(len(st["rows"]) - 1, -1, -1):
                if tekst in st["rows"][i]:
                    return ty + i * self.lh + self.lh / 2
        return self.kursor()[1]

    ostatnie = ""          # ostatnio wykonane polecenie (strzałka w górę je przywraca)

    def wpisz(self, znak):
        self.wpisane += znak
        self._wyslij_pozniej({"k": "pisz", "t": znak})

    def klawisz(self, nazwa, uzupelnienie=None):
        """Backspace, Tab (z podanym dopełnieniem słowa) albo strzałka w górę."""
        self.wpisane = zmien_wpisane(self.wpisane, nazwa, uzupelnienie, self.ostatnie)
        self._wyslij_pozniej({"k": "klawisz", "nazwa": nazwa})

    def enter(self):
        self.ostatnie = self.wpisane
        self._czeka = (self.wpisane, time.time())
        self.wpisane = ""
        self._wyslij_pozniej({"k": "pisz", "t": "\r"})

    def gotowe(self):
        """True, kiedy polecenie się wykonało i PowerShell znowu czeka (wynik jest w self.linie)."""
        if self._czeka is None:
            return True
        polecenie, od = self._czeka
        st = self._stan
        if self.blad or self.zniknal:
            self._czeka = None
            return True
        if not st or st["t"] < od + 0.3:
            return False
        m = self._na_prompcie(st)
        if not m:
            self._stabilny = None
            return False
        klucz = (st["kx"], st["ky"], st["top"], len(st["rows"]))
        if self._stabilny != klucz:
            self._stabilny, self._stabilny_t = klucz, st["t"]
            return False
        if st["t"] - self._stabilny_t < 0.25:
            return False
        self.katalog = m.group(1)
        rows, ky = st["rows"], st["ky"]
        poczatek = -1
        for i in range(ky - 1, -1, -1):
            if rows[i].startswith("PS ") and polecenie[:30] in rows[i]:
                # polecenie mogło się zawinąć na kilka wierszy
                dlugosc = len(rows[i].split("> ", 1)[0]) + 2 + len(polecenie)
                poczatek = i + max(1, -(-dlugosc // st["w"])) - 1
                break
        for i in range(poczatek + 1, ky):
            self._wiersz[len(self.linie)] = st["top"] + i
            self.linie.append(rows[i])
        self._czeka, self._stabilny = None, None
        return True

    def rysuj(self, ekran, dt):
        """Pilnuje prawdziwego okna (pozycja, zamykanie); rysuje tylko to, czego Windows nie umie:
        dziurę po wyrwanym X i czerwony X przy klikaniu."""
        u = ctypes.windll.user32
        if not self._uruchomione:
            self._uruchomione = True
            threading.Thread(target=self._uruchom, daemon=True).start()
        if self.zamykanie is not None:
            self.zamknij()
            return None
        if not self.hwnd:
            return None
        h = ctypes.c_void_p(self.hwnd)
        if not u.IsWindow(h):
            self.zniknal = True
            return None
        r = RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        teraz = (r.left + self.ramka[0] - PRZESUNIECIE[0], r.top + self.ramka[1] - PRZESUNIECIE[1])
        chce = (round(self.x), round(self.y))
        if self._ustawione is None or chce != self._ustawione:
            u.SetWindowPos(h, None, chce[0] - self.ramka[0] + PRZESUNIECIE[0], chce[1] - self.ramka[1] + PRZESUNIECIE[1],
                           0, 0, 0x0001 | 0x0004 | 0x0010 | 0x4000)   # NOSIZE NOZORDER NOACTIVATE ASYNC
            self._ustawione, self._ustawione_t = chce, time.time()
        elif teraz != self._ustawione and time.time() - self._ustawione_t > 0.4:
            # okno przesunął ktoś inny - Ty
            self.x, self.y = teraz
            self._ustawione = teraz
            self.przesuniety = True
        if not (self.bez_x or self.bez_min or self.bez_max or self.x_czerwony):
            return None
        latki = []                         # prostokąty, które zamalowaliśmy
        if self.bez_x or self.bez_min or self.bez_max:
            self._odczytaj_kolor_paska()
        if self.bez_max:
            latki.append(self._zalataj(ekran, self.rect_max()))
        if self.bez_min:
            latki.append(self._zalataj(ekran, self.rect_min()))
        xr = self.rect_x()
        if self.x_czerwony:
            pygame.draw.rect(ekran, (196, 43, 28), xr)
            cx, cy = xr.center
            for a, b in (((-5, -5), (5, 5)), ((-5, 5), (5, -5))):
                pygame.draw.line(ekran, (255, 255, 255), (cx + a[0], cy + a[1]), (cx + b[0], cy + b[1]))
            latki.append(xr)
        elif self.bez_x:
            latki.append(self._zalataj(ekran, xr))
        return latki[0].unionall(latki[1:]) if latki else None

    def _zalataj(self, ekran, r):
        """Zamalowuje wyrwany przycisk kolorem paska - zostają strzępy."""
        pygame.draw.rect(ekran, self._kolor_paska, r)
        cx, cy = r.center
        for dx_, dy_ in ((-6, -4), (5, 3), (-2, 6), (6, -6)):
            pygame.draw.rect(ekran, (150, 150, 150), (cx + dx_, cy + dy_, 2, 2))
        return r

    def _odczytaj_kolor_paska(self):
        if time.time() - self._kolor_t <= 0.5:
            return
        self._kolor_t = time.time()
        u = ctypes.windll.user32
        u.GetDC.restype = ctypes.c_void_p
        dc = u.GetDC(None)
        gdi = ctypes.windll.gdi32
        gdi.GetPixel.restype = ctypes.c_uint32
        probki = []
        for dx in (330, 360, 400, 450):
            if dx < self.szer - 160:
                k = gdi.GetPixel(ctypes.c_void_p(dc), round(self.x) + PRZESUNIECIE[0] + dx,
                                 round(self.y) + PRZESUNIECIE[1] + 6)
                if k != 0xFFFFFFFF:
                    probki.append((k & 0xFF, (k >> 8) & 0xFF, (k >> 16) & 0xFF))
        u.ReleaseDC(None, ctypes.c_void_p(dc))
        if probki:
            self._kolor_paska = max(set(probki), key=probki.count)

    def zamknij(self):
        if self._koniec:
            return
        self._koniec = True
        if self.hwnd:
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self.hwnd), 0x10, 0, 0)   # WM_CLOSE
        if self._proces:
            try:
                self._proces.stdin.close()
                self._proces.terminate()
            except Exception:
                pass
        if self in OTWARTE_KONSOLE:
            OTWARTE_KONSOLE.remove(self)


class PrawdziweUruchom:
    """Prawdziwe okno Run z Windows (to samo co po Win+R), z angielskimi napisami.
    Pająk "wpisuje" w nie powershell wiadomościami do okna; Twoja klawiatura jest w nim zablokowana."""

    prawdziwy = True
    OPIS = "Type the name of a program, folder, document, or Internet resource, and Windows will open it for you."

    def __init__(self, nakladka=None):
        self.szer, self.wys = 420, 213
        self.x = self.y = 0.0
        self.pojawianie = None
        self.hwnd = None
        self.gotowy = False
        self.blad = False
        self.zniknal = False
        self._nakladka = nakladka          # okno pająka - ma zostać na wierzchu
        self._tekst = ""
        self._ok = False
        self._watek_id = None
        self._od = None
        self._koniec = False
        self._edit = self._przycisk = None
        self._font = czcionka(["segoeui.ttf"], 12, "segoeui")
        OTWARTE_KONSOLE.append(self)

    def _dialog(self):
        try:
            self._watek_id = ctypes.windll.kernel32.GetCurrentThreadId()
            ctypes.windll.ole32.CoInitialize(None)
            run = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p,
                                     ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint)((61, ctypes.windll.shell32))
            run(None, None, None, "Run", self.OPIS, 0)       # wraca, gdy okno się zamknie
        except Exception:
            self.blad = True
        if not self._koniec:
            self.zniknal = True

    def _znajdz(self):
        u = ctypes.windll.user32
        WYLICZ = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)
        okna = []

        def sprawdz(h, _):
            b = ctypes.create_unicode_buffer(32)
            u.GetClassNameW(ctypes.c_void_p(h), b, 32)
            if b.value == "#32770" and u.IsWindowVisible(ctypes.c_void_p(h)):
                okna.append(h)
            return True
        if self._watek_id:
            u.EnumThreadWindows(self._watek_id, WYLICZ(sprawdz), None)
        return okna[0] if okna else None

    def _kontrolka(self, nr):
        u = ctypes.windll.user32
        u.GetDlgItem.restype = ctypes.c_void_p
        return u.GetDlgItem(ctypes.c_void_p(self.hwnd), nr)

    def _przygotuj(self):
        u = ctypes.windll.user32
        for nr, napis in ((12305, "&Open:"), (2, "Cancel"), (12288, "&Browse...")):
            u.SetWindowTextW(ctypes.c_void_p(self._kontrolka(nr)), napis)
        u.FindWindowExW.restype = ctypes.c_void_p
        u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
        self._edit = u.FindWindowExW(self._kontrolka(12298), None, "Edit", None)
        self._przycisk = self._kontrolka(1)
        u.SetWindowTextW(ctypes.c_void_p(self._edit), "")
        h = ctypes.c_void_p(self.hwnd)
        u.SetWindowPos(h, ctypes.c_void_p(-1), round(self.x) + PRZESUNIECIE[0], round(self.y) + PRZESUNIECIE[1],
                       0, 0, 0x0001 | 0x0010)
        if self._nakladka:                 # pająk nad oknem
            u.SetWindowPos(ctypes.c_void_p(self._nakladka), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        r = self._prostokat(self.hwnd)
        self.szer, self.wys = r[2], r[3]
        self.gotowy = True

    def _prostokat(self, h):
        r = RECT()
        ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
        return (r.left - PRZESUNIECIE[0], r.top - PRZESUNIECIE[1], r.right - r.left, r.bottom - r.top)

    def rysuj(self, ekran, dt):
        if self._od is None:
            self._od = time.time()
            threading.Thread(target=self._dialog, daemon=True).start()
        if not self.hwnd:
            self.hwnd = self._znajdz()
            if self.hwnd:
                self._przygotuj()
            elif time.time() - self._od > 4:
                self.blad = True
        return None

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.szer, self.wys)

    @property
    def tekst(self):
        return self._tekst

    @tekst.setter
    def tekst(self, nowy):
        if self._edit:
            for z in nowy[len(self._tekst):]:
                ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self._edit), 0x102, ord(z), 0)   # WM_CHAR
        self._tekst = nowy

    @property
    def ok_wcisniety(self):
        return self._ok

    @ok_wcisniety.setter
    def ok_wcisniety(self, wartosc):
        self._ok = wartosc
        if self._przycisk:
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self._przycisk), 0xF3, int(wartosc), 0)   # BM_SETSTATE

    def kursor(self):
        if self._edit:
            x, y, _, h = self._prostokat(self._edit)
            return (x + 4 + self._font.size(self._tekst)[0], y + h / 2)
        return (self.x + 90 + self._font.size(self._tekst)[0], self.y + 115)

    def przycisk_ok(self):
        if self._przycisk:
            x, y, w, h = self._prostokat(self._przycisk)
            return (x + w / 2, y + h / 2)
        return (self.x + 170, self.y + 175)

    def zamknij(self):
        if self._koniec:
            return
        self._koniec = True
        h = self.hwnd or self._znajdz()
        if h:
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(h), 0x111, 2, 0)   # jak "Cancel"
        if self in OTWARTE_KONSOLE:
            OTWARTE_KONSOLE.remove(self)


def rysuj_brak_klawiatury(ekran, x, y, czcionka_napisu, proba):
    """Plakietka "klawiatura wyłączona". `proba` = przed chwilą próbowałeś pisać (trzęsie się)."""
    if proba:
        x += random.uniform(-4, 4)
    r = pygame.Rect(round(x), round(y), 150, 38)
    czerwony = (232, 65, 52)
    pygame.draw.rect(ekran, (38, 38, 38), r, border_radius=6)
    pygame.draw.rect(ekran, czerwony if proba else (110, 110, 110), r, 2 if proba else 1, border_radius=6)
    k = pygame.Rect(r.x + 9, r.y + 10, 30, 19)
    pygame.draw.rect(ekran, (225, 225, 225), k, 1, border_radius=3)
    for wiersz in range(2):
        for kol in range(6):
            pygame.draw.rect(ekran, (225, 225, 225), (k.x + 3 + kol * 4, k.y + 4 + wiersz * 5, 2, 2))
    pygame.draw.line(ekran, (225, 225, 225), (k.x + 8, k.bottom - 4), (k.right - 9, k.bottom - 4), 2)
    pygame.draw.line(ekran, czerwony, (k.x - 2, k.bottom + 3), (k.right + 2, k.y - 4), 3)
    t = czcionka_napisu.render("KEYBOARD OFF", True, (255, 255, 255))
    ekran.blit(t, (r.x + 48, r.centery - t.get_height() // 2))
    return r.inflate(10, 2)


def znajdz_przegladarke():
    import winreg
    for exe in ("brave.exe", "msedge.exe", "chrome.exe"):
        for korzen in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                sciezka = winreg.QueryValue(korzen, "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe)
            except OSError:
                continue
            if os.path.isfile(sciezka.strip('"')):
                return sciezka.strip('"')
    return None


class Zdalne:
    """Małe połączenie (WebSocket) z przeglądarką pająka - protokół DevTools, tylko na tym komputerze."""

    def __init__(self, port, sciezka):
        import socket
        self.s = socket.create_connection(("127.0.0.1", port), timeout=15)
        klucz = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {sciezka} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {klucz}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.bufor = b""
        while b"\r\n\r\n" not in self.bufor:
            self.bufor += self._z_sieci()
        naglowek, self.bufor = self.bufor.split(b"\r\n\r\n", 1)
        if b" 101 " not in naglowek.split(b"\r\n")[0]:
            raise OSError("websocket")
        self.nr = 0

    def _z_sieci(self):
        d = self.s.recv(65536)
        if not d:
            raise OSError("closed")
        return d

    def _czytaj(self, n):
        while len(self.bufor) < n:
            self.bufor += self._z_sieci()
        d, self.bufor = self.bufor[:n], self.bufor[n:]
        return d

    def _ramka(self, kod, dane):
        maska = os.urandom(4)
        n = len(dane)
        dlugosc = bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
        self.s.sendall(bytes([0x80 | kod]) + dlugosc + maska + bytes(b ^ maska[i % 4] for i, b in enumerate(dane)))

    def _wiadomosc(self):
        calosc = b""
        while True:
            a, b = self._czytaj(2)
            n = b & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._czytaj(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._czytaj(8))[0]
            dane = self._czytaj(n)
            kod = a & 0x0F
            if kod == 9:
                self._ramka(10, dane)
                continue
            if kod == 8:
                raise OSError("closed")
            calosc += dane
            if a & 0x80:
                return json.loads(calosc)

    def polecenie(self, metoda, parametry=None):
        self.nr += 1
        self._ramka(1, json.dumps({"id": self.nr, "method": metoda, "params": parametry or {}}).encode())
        while True:
            w = self._wiadomosc()
            if w.get("id") == self.nr:
                return w.get("result", {})

    def js(self, wyrazenie):
        return self.polecenie("Runtime.evaluate", {"expression": wyrazenie, "returnByValue": True}) \
            .get("result", {}).get("value")


# widoczne pole szukania (na stronie bywa też schowane drugie, w nagłówku)
POLE_SZUKANIA = ("[...document.querySelectorAll('input[name=search]')]"
                 ".filter(e => e.getBoundingClientRect().width > 40).pop()")


class PrzegladarkaPajaka:
    """Prawdziwa przeglądarka z osobnym, czystym profilem w trybie prywatnym (nie rusza Twoich kont
    ani historii). Pająk wpisuje w Wikipedii "spiders" i czyta. Twoja klawiatura jest w niej zablokowana."""

    prawdziwy = True
    START = "https://en.wikipedia.org/wiki/Special:Search"

    def __init__(self, monitor):
        self.szer = max(900, min(1100, int(monitor.w * 0.62)))
        self.wys = max(560, min(760, int(monitor.h * 0.74)))
        self.x = self.y = 0.0
        self.hwnd = None
        self.gotowy = False                # strona główna Wikipedii wczytana
        self.blad = False
        self.zniknal = False
        self.zamykanie = None
        self.tytul = ""
        self.artykul = False               # artykuł o pająkach otwarty
        self.ramka = (7, 0, 7, 7)
        self._pole = None                  # pole szukania: (x, y, w, h) względem strony
        self._strona = (self.szer, self.wys - 80)
        self._kolejka = []
        self._blokada = threading.Lock()
        self._uruchomione = False
        self._koniec = False
        self._ustawione = None
        self._font = czcionka(["segoeui.ttf"], 14, "segoeui")
        self.wpisane = ""
        OTWARTE_KONSOLE.append(self)

    def _uruchom(self):
        u = ctypes.windll.user32
        proces = None
        try:
            exe = znajdz_przegladarke()
            if not exe:
                raise RuntimeError("no browser")
            profil = os.path.join(FOLDER_DANYCH, "browser")
            os.makedirs(profil, exist_ok=True)
            plik_portu = os.path.join(profil, "DevToolsActivePort")
            if os.path.isfile(plik_portu):
                try:
                    with open(plik_portu) as f:
                        port_, sciezka_ = f.read().split()[:2]
                    Zdalne(int(port_), sciezka_).polecenie("Browser.close")
                    time.sleep(1.0)
                except Exception:
                    pass
                if os.path.isfile(plik_portu):
                    os.remove(plik_portu)
            przed = set(okna_klasy("Chrome_WidgetWin_1"))
            rx = int(self.x - self.ramka[0] + PRZESUNIECIE[0])
            ry = int(self.y + PRZESUNIECIE[1])
            tryb = "--inprivate" if exe.lower().endswith("msedge.exe") else "--incognito"
            proces = subprocess.Popen([exe, f"--user-data-dir={profil}", tryb, "--no-first-run",
                                       "--no-default-browser-check", "--remote-debugging-port=0", "--lang=en-US",
                                       f"--window-position={rx},{ry}", f"--window-size={self.szer},{self.wys}",
                                       self.START])
            koniec = time.time() + 25
            port = None
            while time.time() < koniec and not (port and self.hwnd) and not self._koniec:
                time.sleep(0.15)
                if not port and os.path.isfile(plik_portu):
                    with open(plik_portu) as f:
                        linie = f.read().split()
                    port = int(linie[0]) if linie else None
                if not self.hwnd:
                    for h in okna_klasy("Chrome_WidgetWin_1"):
                        pid = ctypes.wintypes.DWORD()
                        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
                        if h not in przed and pid.value == proces.pid:
                            self.hwnd = h
            if self._koniec:
                self._sprzataj()
                return
            if not (port and self.hwnd):
                raise RuntimeError("no window")
            import http.client
            strona = None
            while time.time() < koniec and not strona:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("GET", "/json/list")
                lista = json.loads(c.getresponse().read())
                c.close()
                strona = next((t for t in lista if t.get("type") == "page" and "wikipedia" in t.get("url", "")), None)
                if not strona:
                    time.sleep(0.3)
            zdalne = Zdalne(port, "/" + strona["webSocketDebuggerUrl"].split("/", 3)[3])
            ostatnio = 0.0
            while not self._koniec:
                with self._blokada:
                    zadania, self._kolejka = self._kolejka, []
                for rodzaj, dane in zadania:
                    if rodzaj == "tekst":
                        zdalne.js(POLE_SZUKANIA + ".focus()")
                        zdalne.polecenie("Input.insertText", {"text": dane})
                    elif rodzaj == "enter":
                        # jak Enter w wyszukiwarce: Wikipedia od razu otwiera pasujący artykuł
                        zdalne.polecenie("Page.navigate", {
                            "url": self.START + "?go=Go&search=" + urllib.parse.quote(self.wpisane)})
                    elif rodzaj == "przewin":
                        zdalne.js(f"window.scrollBy({{top: {int(dane)}, behavior: 'smooth'}})")
                if time.time() - ostatnio > 0.3:
                    ostatnio = time.time()
                    stan = zdalne.js(
                        "(() => { const i = " + POLE_SZUKANIA + "; const r = i && i.getBoundingClientRect();"
                        "return {t: document.title, g: document.readyState, w: innerWidth, h: innerHeight,"
                        " p: r ? [r.x, r.y, r.width, r.height] : null, a: location.pathname}; })()") or {}
                    self.tytul = stan.get("t", "")
                    self._strona = (stan.get("w") or self._strona[0], stan.get("h") or self._strona[1])
                    self._pole = stan.get("p") or self._pole
                    wczytana = stan.get("g") in ("interactive", "complete")
                    if wczytana and stan.get("p"):
                        self.gotowy = True
                    self.artykul = wczytana and "spider" in stan.get("a", "").lower()
                time.sleep(0.03)
            try:
                zdalne.polecenie("Browser.close")
            except Exception:
                pass
        except Exception:
            if self._koniec:
                return
            if self.hwnd and not u.IsWindow(ctypes.c_void_p(self.hwnd)):
                self.zniknal = True
            else:
                self.blad = True

    def _sprzataj(self):
        if self.hwnd:
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(self.hwnd), 0x10, 0, 0)

    def _dodaj(self, rodzaj, dane=None):
        with self._blokada:
            self._kolejka.append((rodzaj, dane))

    def wpisz(self, z):
        self.wpisane += z
        self._dodaj("tekst", z)

    def enter(self):
        self._dodaj("enter")

    def przewin(self, ile):
        self._dodaj("przewin", ile)

    def _lewy_gorny_strony(self):
        w, h = self._strona
        return (self.x + (self.szer - w) / 2, self.y + self.wys - h)

    def kursor(self):
        sx, sy = self._lewy_gorny_strony()
        if self._pole:
            px, py, pw, ph = self._pole
            return (sx + px + 34 + self._font.size(self.wpisane)[0], sy + py + ph / 2)
        return (self.x + self.szer / 2, self.y + 110)

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.szer, self.wys)

    def przycisk_x(self):
        return (self.x + self.szer - 24, self.y + 18)

    def rysuj(self, ekran, dt):
        u = ctypes.windll.user32
        if not self._uruchomione:
            self._uruchomione = True
            threading.Thread(target=self._uruchom, daemon=True).start()
        if not self.hwnd:
            return None
        h = ctypes.c_void_p(self.hwnd)
        if not u.IsWindow(h):
            self.zniknal = True
            return None
        r, w = RECT(), RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(w), ctypes.sizeof(w)) == 0:
            self.ramka = (w.left - r.left, w.top - r.top, r.right - w.right, r.bottom - w.bottom)
            self.szer, self.wys = w.right - w.left, w.bottom - w.top
        chce = (round(self.x), round(self.y))
        teraz = (r.left + self.ramka[0] - PRZESUNIECIE[0], r.top + self.ramka[1] - PRZESUNIECIE[1])
        if chce != self._ustawione:
            u.SetWindowPos(h, None, chce[0] - self.ramka[0] + PRZESUNIECIE[0], chce[1] - self.ramka[1] + PRZESUNIECIE[1],
                           0, 0, 0x0001 | 0x0004 | 0x0010 | 0x4000)
            self._ustawione = chce
            self._od = time.time()
        elif teraz != chce and time.time() - self._od > 0.4:
            self.x, self.y = teraz                   # przesunąłeś okno
            self._ustawione = teraz
        return None

    def zamknij(self):
        if self._koniec:
            return
        self._koniec = True
        self._sprzataj()
        if self in OTWARTE_KONSOLE:
            OTWARTE_KONSOLE.remove(self)


def nowa_przegladarka(monitor):
    """Przeglądarka pająka albo None (w trybie okna lub gdy żadnej nie ma)."""
    if TRYB_OKNA or not PRAWDZIWY_POWERSHELL or not znajdz_przegladarke():
        return None
    return PrzegladarkaPajaka(monitor)


def eksplorator_mozliwy():
    return TRYB_OKNA or PRAWDZIWY_POWERSHELL


def nowe_okno_eksploratora(monitor):
    if TRYB_OKNA or not PRAWDZIWY_POWERSHELL:
        return OknoEksploratoraRysowane(monitor)
    return OknoEksploratora(monitor)


# Pyta Windows (UI Automation), gdzie na pasku zadań jest przycisk Eksploratora - niczego nie klika
SKRYPT_PASKA = (
    "Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes;"
    "$A = [System.Windows.Automation.AutomationElement];"
    "foreach ($k in 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd') {"
    " foreach ($p in $A::RootElement.FindAll('Children',"
    " (New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty, $k)))) {"
    " $r = $p.Current.BoundingRectangle; $l = \"$($r.X) $($r.Y) $($r.Width) $($r.Height)\";"
    " foreach ($e in $p.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition)) {"
    " if ($e.Current.AutomationId -match 'Microsoft.Windows.Explorer') {"
    " $b = $e.Current.BoundingRectangle; \"$l $($b.X) $($b.Y) $($b.Width) $($b.Height)\" } } } }")


def przy_pasku(pasek, przycisk, monitor):
    """Punkt na wewnętrznej krawędzi paska zadań (przy przycisku) i kierunek w głąb ekranu.
    Pasek może być na dole, u góry albo z boku; schowany automatycznie - bierzemy krawędź ekranu."""
    cx, cy = przycisk.center
    if pasek.w >= pasek.h:
        if pasek.centery > monitor.centery:
            return (cx, min(pasek.top, monitor.bottom)), (0, -1)
        return (cx, max(pasek.bottom, monitor.top)), (0, 1)
    if pasek.centerx > monitor.centerx:
        return (min(pasek.left, monitor.right), cy), (-1, 0)
    return (max(pasek.right, monitor.left), cy), (1, 0)


class OknoEksploratora:
    """Prawdziwe okno Eksploratora plików (nowe, otwarte przez pająka - Twoich okien nie rusza).
    Pająk wchodzi do środka, minimalizuje je razem ze sobą i siedzi na pasku zadań."""

    prawdziwy = True
    blokada = False                        # klawiatura w nim działa normalnie
    wraca_samo = False                     # zminimalizowane ma zostać zminimalizowane

    def __init__(self, monitor):
        self.monitor = monitor
        self.szer, self.wys = min(980, monitor.w - 200), min(600, monitor.h - 260)
        self.x, self.y = monitor.centerx - self.szer / 2, monitor.top + monitor.h * 0.12
        self.hwnd = None
        self.gotowy = self.blad = self.zniknal = False
        self.zwiniete = False              # zminimalizował je pająk (a nie Ty)
        self.prost = pygame.Rect(round(self.x), round(self.y), self.szer, self.wys)
        self.baza = None                   # gdzie okno stoi naprawdę (gdy się trzęsie)
        self._przed = set(okna_klasy("CabinetWClass"))
        self._start = None
        self._skala = 1.0
        self.pasek = self._pasek_domyslny()
        threading.Thread(target=self._znajdz_przycisk, daemon=True).start()
        OTWARTE_KONSOLE.append(self)

    def _okno(self):
        return ctypes.c_void_p(self.hwnd)

    def _monitor(self, x, y):
        ms = [m.move(-PRZESUNIECIE[0], -PRZESUNIECIE[1]) for m in monitory()]
        return next((m for m in ms if m.collidepoint(x, y)), self.monitor)

    def _pasek_domyslny(self):
        u = ctypes.windll.user32
        u.FindWindowW.restype = ctypes.c_void_p
        h = u.FindWindowW("Shell_TrayWnd", None)
        w = RECT()
        if not h or not u.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(w)):
            return (self.monitor.centerx, self.monitor.bottom), (0, -1)
        r = pygame.Rect(w.left - PRZESUNIECIE[0], w.top - PRZESUNIECIE[1], w.right - w.left, w.bottom - w.top)
        return przy_pasku(r, r, self._monitor(*r.center))

    def _znajdz_przycisk(self):
        try:
            wynik = subprocess.run(["powershell", "-NoProfile", "-Command", SKRYPT_PASKA], capture_output=True,
                                   text=True, timeout=15, creationflags=0x08000000).stdout
            znalezione = []
            for linia in wynik.splitlines():
                n = [round(float(z.replace(",", "."))) for z in linia.split()]
                if len(n) == 8 and n[6] > 0:
                    znalezione.append([pygame.Rect(*n[i:i + 4]).move(-PRZESUNIECIE[0], -PRZESUNIECIE[1])
                                       for i in (0, 4)])
            if znalezione:
                # najlepiej pasek na tym samym monitorze, co okno
                pasek, przycisk = min(znalezione, key=lambda z: not self.monitor.collidepoint(z[1].center))
                self.pasek = przy_pasku(pasek, przycisk, self._monitor(*przycisk.center))
        except Exception:
            pass                           # trudno - zostaje środek paska

    def _ustaw(self, x, y, w=0, h=0):
        flagi = 0x0004 | 0x0010 | (0 if w else 0x0001)           # NOZORDER NOACTIVATE (NOSIZE)
        ctypes.windll.user32.SetWindowPos(self._okno(), None, round(x), round(y), w, h, flagi)

    def rysuj(self, ekran, dt):
        u = ctypes.windll.user32
        if self._start is None:
            self._start = time.time()
            try:
                subprocess.Popen(["explorer.exe", "shell:MyComputerFolder"])
            except OSError:
                self.blad = True
        if self.hwnd is None:
            nowe = [h for h in okna_klasy("CabinetWClass") if h not in self._przed]
            if nowe:
                self.hwnd = nowe[0]
                self._start = time.time()
            elif time.time() - self._start > 10:
                self.blad = True        # nie wyskoczyło nowe okno (np. otworzyło się w nowej karcie) - nic nie ruszamy
            return None
        if not u.IsWindow(self._okno()):
            self.zniknal = True
            return None
        if not self.gotowy:
            if u.IsZoomed(self._okno()):
                u.ShowWindow(self._okno(), 4)        # otworzyło się zmaksymalizowane
            # Eksplorator przez chwilę sam ustawia swoje okno - pilnujemy, żeby stanęło na swoim miejscu
            self._ustaw(self.x + PRZESUNIECIE[0], self.y + PRZESUNIECIE[1], self.szer, self.wys)
            self.gotowy = time.time() - self._start > 0.5
        if not self.zminimalizowane():
            w = RECT()
            if ctypes.windll.dwmapi.DwmGetWindowAttribute(self._okno(), 9, ctypes.byref(w), ctypes.sizeof(w)) == 0:
                self.prost = pygame.Rect(w.left - PRZESUNIECIE[0], w.top - PRZESUNIECIE[1],
                                         w.right - w.left, w.bottom - w.top)
            try:
                self._skala = u.GetDpiForWindow(self._okno()) / 96.0
            except Exception:
                pass
        return None

    def trzes(self, sila):
        """Okno drga, kiedy pająk się do niego przeciska. 0 = wraca na swoje miejsce."""
        if not self.hwnd or self.zminimalizowane():
            return
        if self.baza is None:
            if not sila:
                return
            w = RECT()
            ctypes.windll.user32.GetWindowRect(self._okno(), ctypes.byref(w))
            self.baza = (w.left, w.top)
        self._ustaw(self.baza[0] + random.uniform(-sila, sila), self.baza[1] + random.uniform(-sila, sila) * 0.6)
        if not sila:
            self.baza = None

    def zminimalizowane(self):
        return bool(self.hwnd and ctypes.windll.user32.IsIconic(self._okno()))

    def minimalizuj(self):
        self.zwiniete = True
        if self.hwnd:
            ctypes.windll.user32.ShowWindow(self._okno(), 6)         # SW_MINIMIZE

    def przywroc(self):
        self.zwiniete = False
        if self.hwnd:
            ctypes.windll.user32.ShowWindow(self._okno(), 4)         # SW_SHOWNOACTIVATE

    def przycisk(self, nazwa):
        """Środek przycisku w pasku tytułu: 'min', 'max' albo 'x'."""
        k = {"x": 23, "max": 69, "min": 115}[nazwa] * self._skala
        return (self.prost.right - k, self.prost.top + 16 * self._skala)

    def zwolnij(self):
        """Okno zostaje Tobie (pająk go już nie pilnuje, nie zamknie i nie trzyma na wierzchu)."""
        if self in OTWARTE_KONSOLE:
            OTWARTE_KONSOLE.remove(self)
        if self.hwnd:
            ctypes.windll.user32.SetWindowPos(self._okno(), ctypes.c_void_p(-2), 0, 0, 0, 0,
                                              0x0001 | 0x0002 | 0x0010)      # HWND_NOTOPMOST

    def zamknij(self):
        if self.hwnd and ctypes.windll.user32.IsWindow(self._okno()):
            ctypes.windll.user32.PostMessageW(self._okno(), 0x10, 0, 0)
        if self in OTWARTE_KONSOLE:
            OTWARTE_KONSOLE.remove(self)


class OknoEksploratoraRysowane:
    """To samo, ale narysowane - dla trybu w oknie (--window)."""

    prawdziwy = False
    hwnd = None
    NAWIGACJA = ["Home", "Gallery", "Desktop", "Downloads", "Flies", "Webs"]
    FOLDERY = ["flies", "more flies", "webs", "snacks", "humans", "8 socks", "do not open", "naps"]

    def __init__(self, monitor):
        self.szer, self.wys = min(820, monitor.w - 240), min(470, monitor.h - 250)
        self.prost = pygame.Rect(round(monitor.centerx - self.szer / 2), round(monitor.top + monitor.h * 0.12),
                                 self.szer, self.wys)
        self.ui = czcionka(["segoeui.ttf"], 13, "segoeui")
        plik = sciezka_czcionki("SegoeIcons.ttf", "segmdl2.ttf")
        self.ikony = pygame.font.Font(plik, 10) if plik else None
        self.pasek = (monitor.centerx, monitor.bottom - PASEK_OKNA), (0, -1)
        self.gotowy = self.blad = self.zniknal = self.zwiniete = False
        self.faza = 0.0                    # 0 = zwinięte / niewidoczne, 1 = całe
        self.otwieranie = True
        self.drga = 0.0

    def rysuj(self, ekran, dt):
        self.faza = max(0.0, min(1.0, self.faza + (-dt if self.zwiniete else dt) / 0.24))
        if self.faza >= 1:
            self.gotowy, self.otwieranie = True, False
        if self.faza <= 0:
            return None
        r = self.prost.move(random.uniform(-self.drga, self.drga), random.uniform(-self.drga, self.drga) * 0.6)
        if self.faza >= 1:
            self._rysuj_na(ekran, r)
            return r
        a = wygladzenie(self.faza)
        obraz = pygame.Surface(r.size)
        self._rysuj_na(obraz, pygame.Rect(0, 0, r.w, r.h))
        k = 0.85 + 0.15 * a if self.otwieranie else max(0.04, a)
        obraz = pygame.transform.smoothscale(obraz, (max(1, int(r.w * k)), max(1, int(r.h * k))))
        sx, sy = r.center if self.otwieranie else (
            self.pasek[0][0] + (r.centerx - self.pasek[0][0]) * a, self.pasek[0][1] + (r.centery - self.pasek[0][1]) * a)
        return ekran.blit(obraz, obraz.get_rect(center=(sx, sy)))

    def _tekst(self, ekran, napis, x, y, kolor, tlo, srodek=False):
        t = self.ui.render(napis, True, kolor, tlo)
        ekran.blit(t, (x - t.get_width() // 2 if srodek else x, y - t.get_height() // 2))

    def _rysuj_na(self, ekran, r):
        ciemny, pasek, bialy = (25, 25, 25), (43, 43, 43), (240, 240, 240)
        pygame.draw.rect(ekran, (70, 70, 70), r, border_radius=8)
        pygame.draw.rect(ekran, (32, 32, 32), r.inflate(-2, -2), border_radius=7)
        pygame.draw.rect(ekran, pasek, (r.x + 8, r.y + 8, 220, 34), border_top_left_radius=8, border_top_right_radius=8)
        pygame.draw.rect(ekran, (255, 202, 70), (r.x + 20, r.y + 19, 16, 12), border_radius=2)
        self._tekst(ekran, "Web", r.x + 46, r.y + 25, bialy, pasek)
        pygame.draw.rect(ekran, pasek, (r.x + 1, r.y + 41, r.w - 2, 44))
        pygame.draw.rect(ekran, (56, 56, 56), (r.x + 120, r.y + 48, r.w - 330, 30), border_radius=4)
        self._tekst(ekran, "This PC   >   Web   >   Flies", r.x + 134, r.y + 63, bialy, (56, 56, 56))
        pygame.draw.rect(ekran, (56, 56, 56), (r.right - 200, r.y + 48, 186, 30), border_radius=4)
        self._tekst(ekran, "Search Flies", r.right - 188, r.y + 63, (160, 160, 160), (56, 56, 56))
        for i, znak in enumerate("\uE72B\uE72A\uE74A"):
            self._glif(ekran, znak, r.x + 26 + i * 34, r.y + 63, bialy, pasek)
        pygame.draw.rect(ekran, ciemny, (r.x + 1, r.y + 85, r.w - 2, r.h - 86),
                         border_bottom_left_radius=7, border_bottom_right_radius=7)
        for i, nazwa in enumerate(self.NAWIGACJA):
            y = r.y + 112 + i * 34
            if nazwa == "Flies":
                pygame.draw.rect(ekran, (50, 50, 50), (r.x + 8, y - 15, 168, 30), border_radius=4)
            self._tekst(ekran, nazwa, r.x + 44, y, bialy, (50, 50, 50) if nazwa == "Flies" else ciemny)
            pygame.draw.rect(ekran, (110, 150, 210), (r.x + 20, y - 6, 13, 11), border_radius=2)
        pygame.draw.line(ekran, (50, 50, 50), (r.x + 186, r.y + 92), (r.x + 186, r.bottom - 10))
        kolumny = max(1, (r.w - 220) // 138)
        for i, nazwa in enumerate(self.FOLDERY):
            x = r.x + 262 + (i % kolumny) * 138
            y = r.y + 146 + (i // kolumny) * 128
            if y + 60 > r.bottom:
                break
            pygame.draw.rect(ekran, (214, 158, 46), (x - 32, y - 30, 30, 14), border_radius=3)
            pygame.draw.rect(ekran, (255, 202, 70), (x - 32, y - 22, 64, 46), border_radius=4)
            pygame.draw.rect(ekran, (255, 217, 122), (x - 32, y - 14, 64, 38), border_radius=4)
            self._tekst(ekran, nazwa, x, y + 42, bialy, ciemny, True)
        for znak, dx in (("\uE921", 115), ("\uE922", 69), ("\uE8BB", 23)):
            self._glif(ekran, znak, r.right - dx, r.y + 17, bialy, (32, 32, 32))

    def _glif(self, ekran, znak, cx, cy, kolor, tlo):
        if self.ikony:
            g = self.ikony.render(znak, True, kolor, tlo)
            ekran.blit(g, g.get_rect(center=(cx, cy)))

    def trzes(self, sila):
        self.drga = sila

    def zminimalizowane(self):
        return self.zwiniete

    def minimalizuj(self):
        self.zwiniete = True

    def przywroc(self):
        self.zwiniete = False

    def przycisk(self, nazwa):
        return (self.prost.right - {"x": 23, "max": 69, "min": 115}[nazwa], self.prost.top + 16)

    def zwolnij(self):
        pass

    def zamknij(self):
        self.zniknal = True


def brama_okna(r, monitor, skad):
    """(punkt na zewnątrz, punkt w środku) najbliższej krawędzi okna, przy której jest miejsce."""
    y = max(r.top + 170, min(r.bottom - 120, skad[1]))
    x = max(r.left + 190, min(r.right - 170, skad[0]))
    bramy = [((r.left - 95, y), (r.left + 150, y)), ((r.right + 95, y), (r.right - 130, y)),
             ((x, r.bottom + 95), (x, r.bottom - 120))]
    wolne = [b for b in bramy if monitor.inflate(-80, -80).collidepoint(b[0])] or bramy
    return min(wolne, key=lambda b: math.dist(b[0], skad))


class Jazda:
    """Pająk jedzie na oknie, które ciągniesz. Szybkie potrząsanie go strąca."""

    def __init__(self, poz):
        self.poz, self.kier, self.zwroty, self.t = tuple(poz), (0, 0), [], 0.0

    def ruch(self, poz, dt):
        """(przesunięcie x, y, czy go wytrząsnąłeś)"""
        self.t += dt
        dx, dy = poz[0] - self.poz[0], poz[1] - self.poz[1]
        self.poz = tuple(poz)
        if math.hypot(dx, dy) > 4:
            if dx * self.kier[0] + dy * self.kier[1] < 0:
                self.zwroty.append(self.t)
            self.kier = (dx, dy)
        self.zwroty = [z for z in self.zwroty if self.t - z < 1.6]
        return dx, dy, len(self.zwroty) >= 4


class ObceOkno:
    """Twoje okno, na którym pająk siada. Niczego w nim nie zmienia - tylko patrzy, gdzie ono jest."""

    def __init__(self, hwnd):
        self.hwnd = hwnd

    def prostokat(self):
        """None, gdy okno zamknięte, zminimalizowane albo zmaksymalizowane."""
        u = ctypes.windll.user32
        h = ctypes.c_void_p(self.hwnd)
        if not u.IsWindowVisible(h) or u.IsIconic(h) or u.IsZoomed(h):
            return None
        w = RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(w), ctypes.sizeof(w)):
            return None
        return pygame.Rect(w.left - PRZESUNIECIE[0], w.top - PRZESUNIECIE[1], w.right - w.left, w.bottom - w.top)

    def na_wierzchu(self):
        """Czy górna krawędź okna jest widoczna (nic jej nie zasłania)."""
        r = self.prostokat()
        if r is None:
            return False
        u = ctypes.windll.user32
        u.WindowFromPoint.restype = ctypes.c_void_p
        u.WindowFromPoint.argtypes = [ctypes.wintypes.POINT]
        u.GetAncestor.restype = ctypes.c_void_p
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        return all(u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(
            round(r.left + r.w * k) + PRZESUNIECIE[0], r.top + 12 + PRZESUNIECIE[1])), 2) == self.hwnd
            for k in (0.3, 0.6))


def okna_do_siedzenia(monitory_):
    """Zwykłe, widoczne okna programów, nad którymi jest miejsce na pająka."""
    if TRYB_OKNA:
        return []
    u = ctypes.windll.user32
    nasze = [o.hwnd for o in OTWARTE_KONSOLE]
    wynik = []
    WYLICZ = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)

    def sprawdz(h, _):
        uchwyt = ctypes.c_void_p(h)
        if h in nasze or not u.IsWindowVisible(uchwyt) or u.IsIconic(uchwyt) or not u.GetWindowTextLengthW(uchwyt):
            return True
        if u.GetWindowLongW(uchwyt, -20) & (0x80 | 0x08000000):        # okna narzędziowe / nieaktywne
            return True
        pid = ctypes.wintypes.DWORD()
        u.GetWindowThreadProcessId(uchwyt, ctypes.byref(pid))
        ukryte = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(uchwyt, 14, ctypes.byref(ukryte), 4)     # DWMWA_CLOAKED
        if pid.value == os.getpid() or ukryte.value:
            return True
        okno = ObceOkno(h)
        r = okno.prostokat()
        if r and r.w > 420 and r.h > 200 and any(
                m.left <= r.left + 150 and r.right - 150 <= m.right and m.top + 150 < r.top < m.bottom - 160
                for m in monitory_) and okno.na_wierzchu():
            wynik.append(okno)
        return True
    u.EnumWindows(WYLICZ(sprawdz), None)
    return wynik


class Mucha:
    """Mucha na pulpicie: lata, siada, ucieka przed kursorem. Można ją pacnąć kliknięciem."""

    def __init__(self, monitor, x=None, y=None):
        self.m = monitor
        if x is None:
            x = random.choice([monitor.left + 8, monitor.right - 8])
            y = random.uniform(monitor.top + 120, monitor.bottom - 200)
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.kat = 0.0
        self.tryb, self.t = "lata", 0.0       # lata / siedzi / owinieta / odlatuje
        self.zycie = 0.0
        self.ile_lotu = random.uniform(3.0, 5.5)
        self.cel = None
        self.owiniecie = 0.0
        self.bzyk = random.uniform(1, 3)

    def _nowy_cel(self):
        m = self.m
        return random.uniform(m.left + 120, m.right - 120), random.uniform(m.top + 120, m.bottom - 170)

    def sploszona(self):
        self.tryb, self.t, self.cel = "lata", 0.0, self._nowy_cel()
        self.ile_lotu = random.uniform(2.0, 4.0)

    def trafiona(self, x, y):
        return self.tryb != "owinieta" and math.dist((x, y), (self.x, self.y)) < 26

    def poza(self):
        return not self.m.inflate(60, 60).collidepoint(self.x, self.y)

    def aktualizuj(self, dt, kursor):
        self.t += dt
        self.zycie += dt
        if self.tryb == "owinieta":
            return
        if self.tryb == "siedzi":
            if math.dist(kursor, (self.x, self.y)) < 85:
                self.sploszona()
            elif random.random() < dt * 0.7:
                self.kat += random.uniform(-50, 50)
                self.x += random.uniform(-7, 7)
                self.y += random.uniform(-7, 7)
            return
        if self.tryb == "odlatuje":
            self.cel = (self.m.left - 300 if self.x < self.m.centerx else self.m.right + 300, self.y - 60)
        elif self.cel is None or math.dist(self.cel, (self.x, self.y)) < 40 or random.random() < dt * 0.9:
            self.cel = self._nowy_cel()
        dx, dy = self.cel[0] - self.x, self.cel[1] - self.y
        d = math.hypot(dx, dy) or 1
        self.vx += (dx / d * 1150 - self.vx * 2.6 + random.uniform(-2600, 2600)) * dt
        self.vy += (dy / d * 1150 - self.vy * 2.6 + random.uniform(-2600, 2600)) * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.kat = math.degrees(math.atan2(-self.vx, -self.vy))
        if self.tryb == "lata":
            self.x = max(self.m.left + 10, min(self.m.right - 10, self.x))
            self.y = max(self.m.top + 10, min(self.m.bottom - 10, self.y))
            if self.t > self.ile_lotu and self.m.inflate(-240, -300).collidepoint(self.x, self.y):
                self.tryb, self.t, self.vx, self.vy = "siedzi", 0.0, 0.0, 0.0

    def rysuj(self, ekran):
        a = math.radians(self.kat)
        c, sn = math.cos(a), math.sin(a)
        x, y = self.x, self.y

        def pkt(px, py):
            return x + px * c + py * sn, y - px * sn + py * c

        if self.owiniecie < 1:
            machniecie = random.choice((-1, 1)) if self.tryb in ("lata", "odlatuje") else 0
            for strona in (-1, 1):
                koniec = pkt(strona * (13 if machniecie else 6), 7 - 9 * (machniecie > 0))
                for gr, kolor in ((4, KOLOR_CIENIA), (2, (190, 205, 225))):
                    pygame.draw.line(ekran, kolor, pkt(strona * 2, -1), koniec, gr)
                if not machniecie:
                    for dy_ in (-5, 1, 6):             # nóżki
                        pygame.draw.line(ekran, (190, 190, 190), pkt(0, dy_ * 0.5), pkt(strona * 8, dy_), 1)
            for px, py, r in ((0, -6, 4), (0, 0, 4), (0, 6, 3)):
                q = pkt(px, py)
                pygame.draw.circle(ekran, KOLOR_CIENIA, (q[0] + 1, q[1] + 1), r + 1)
                pygame.draw.circle(ekran, KOLOR_ZNAKOW, q, r)
            for strona in (-1, 1):
                pygame.draw.circle(ekran, (220, 60, 50), pkt(strona * 2.5, -8), 2)
        if self.owiniecie > 0:
            # nitki zawijają ją w kokon
            ile = int(14 * self.owiniecie)
            for i in range(ile):
                yy = -13 + 26 * (i / 13)
                polowa = 11 * math.sqrt(max(0.05, 1 - (yy / 14) ** 2))
                pygame.draw.line(ekran, KOLOR_CIENIA, pkt(-polowa, yy + 2), pkt(polowa, yy - 1), 3)
                pygame.draw.line(ekran, (236, 238, 244), pkt(-polowa, yy + 1), pkt(polowa, yy - 2), 2)
        return pygame.Rect(int(x) - 20, int(y) - 20, 40, 40)


class Wylinka:
    """Stara skórka pająka: stoi pusta na pulpicie, aż się rozsypie (albo ją dotkniesz)."""

    def __init__(self, pajak, tlo):
        r = int(pajak.zasieg * 1.35)
        ox, oy = int(pajak.x) - r, int(pajak.y) - r

        class Plotno:                                  # pająk rysuje się na kawałku zamiast na całym ekranie
            def __init__(self):
                self.pow = pygame.Surface((2 * r, 2 * r))
                self.pow.fill(tlo)

            def blit(self, co, gdzie):
                self.pow.blit(co, (gdzie[0] - ox, gdzie[1] - oy))

        plotno = Plotno()
        pajak.rysuj(plotno)
        maska = pygame.mask.from_threshold(plotno.pow, tlo, (1, 1, 1, 255))
        maska.invert()
        czesci = maska.get_bounding_rects()
        obrys = czesci[0].unionall(czesci[1:]) if czesci else pygame.Rect(0, 0, 1, 1)
        self.obraz = maska.to_surface(setcolor=(112, 108, 98), unsetcolor=tlo).subsurface(obrys).copy()
        self.obraz.set_colorkey(tlo)
        self.x, self.y = ox + obrys.x, oy + obrys.y
        self.srodek = (pajak.x, pajak.y)
        self.t = 0.0

    def dotknieta(self, x, y):
        return math.dist((x, y), self.srodek) < 60

    def rysuj(self, ekran):
        return ekran.blit(self.obraz, (self.x, self.y))


def rysuj_kokon(ekran, x, y, rozmiar, drga):
    """Kokon z jajami: owal z nitek, przez które prześwitują małe kropki."""
    x, y = x + random.uniform(-drga, drga), y + random.uniform(-drga, drga)
    w, h = max(4, int(54 * rozmiar)), max(4, int(66 * rozmiar))
    r = pygame.Rect(int(x - w / 2), int(y - h / 2), w, h)
    pygame.draw.ellipse(ekran, KOLOR_CIENIA, r.inflate(4, 4))
    pygame.draw.ellipse(ekran, (226, 224, 214), r)
    for i in range(9):
        a = i * 2.4
        q = (x + math.cos(a) * w * 0.28 * (0.4 + i % 3 * 0.3), y + math.sin(a) * h * 0.28 * (0.4 + i % 3 * 0.3))
        pygame.draw.circle(ekran, (168, 160, 140), q, max(1, int(4 * rozmiar)))
    for i in range(-2, 3):
        pygame.draw.arc(ekran, (250, 250, 246), r.inflate(-4, -h * 0.25 * abs(i)).move(0, i * 5), 0.3, 2.8, 1)
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):             # nitki, na których wisi
        pygame.draw.line(ekran, (200, 204, 214), (x + dx * w * 0.36, y + dy * h * 0.36),
                         (x + dx * w * 0.95, y + dy * h * 0.8), 1)
    return pygame.Rect(int(x - w) - 4, int(y - h) - 4, 2 * w + 8, 2 * h + 8)


class OknoUruchom:
    """Okno Run (Win+R) jak w Windows 11 - rysowane; pająk wpisuje w nie powershell."""

    def __init__(self):
        self.ui = czcionka(["segoeui.ttf"], 12, "segoeui")
        ikony = sciezka_czcionki("SegoeIcons.ttf", "segmdl2.ttf")
        self.ikony = pygame.font.Font(ikony, 10) if ikony else None
        self.male_ikony = pygame.font.Font(ikony, 8) if ikony else None
        self.opis = ["Type the name of a program, folder, document, or Internet",
                     "resource, and Windows will open it for you."]
        self.przyciski = ["OK", "Cancel", "Browse..."]
        self.szer, self.wys = 400, 208
        self.x = self.y = 0.0
        self.tekst = ""
        self.ok_wcisniety = False
        self.pojawianie = None
        self.czas = 0.0

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.szer, self.wys)

    def pole(self, r=None):
        r = r or self.rect()
        return pygame.Rect(r.x + 60, r.y + 98, r.w - 72, 23)

    def przycisk(self, i, r=None):
        r = r or self.rect()
        w, h = 75, 23
        return pygame.Rect(r.right - 12 - (3 - i) * w - (2 - i) * 6, r.bottom - 13 - h, w, h)

    def kursor(self):
        p = self.pole()
        return (p.x + 4 + self.ui.size(self.tekst)[0], p.centery)

    def przycisk_ok(self):
        return self.przycisk(0).center

    def rysuj(self, ekran, dt):
        self.czas += dt
        r = self.rect()
        if self.pojawianie is not None:
            self.pojawianie = min(1.0, self.pojawianie + dt / 0.15)
            skala = 0.92 + 0.08 * wygladzenie(self.pojawianie)
            if self.pojawianie >= 1:
                self.pojawianie = None
            pow = pygame.Surface(r.size)
            pow.fill(KLUCZ)
            pow.set_colorkey(KLUCZ)
            self._rysuj_na(pow, pygame.Rect(0, 0, *r.size))
            pow = pygame.transform.scale(pow, (max(1, int(r.w * skala)), max(1, int(r.h * skala))))
            return ekran.blit(pow, pow.get_rect(center=r.center))
        self._rysuj_na(ekran, r)
        return r

    def _ikona_run(self, ekran, x, y, s):
        """Ikona okna Run: okienko z niebieskim paskiem i strzałką."""
        k = s / 32
        okno = pygame.Rect(round(x), round(y + 4 * k), round(30 * k), round(24 * k))
        pygame.draw.rect(ekran, (252, 252, 252), okno)
        pygame.draw.rect(ekran, (110, 110, 110), okno, 1)
        pygame.draw.rect(ekran, (0, 120, 215), (okno.x, okno.y, okno.w, max(2, round(6 * k))))
        a, b = (x + 9 * k, y + 22 * k), (x + 19 * k, y + 14 * k)
        pygame.draw.line(ekran, (0, 120, 215), a, b, max(1, round(2 * k)))
        pygame.draw.polygon(ekran, (0, 120, 215), [(b[0] + 3 * k, b[1] - 3 * k), (b[0] - 5 * k, b[1] - 2 * k),
                                                   (b[0] + 2 * k, b[1] + 5 * k)])

    def _glif(self, ekran, czcionka_ikon, znak, cx, cy, kolor, tlo):
        if czcionka_ikon:
            g = czcionka_ikon.render(znak, True, kolor, tlo)
            ekran.blit(g, g.get_rect(center=(round(cx), round(cy))))
        elif znak == "\uE8BB":
            pygame.draw.line(ekran, kolor, (cx - 5, cy - 5), (cx + 5, cy + 5))
            pygame.draw.line(ekran, kolor, (cx - 5, cy + 5), (cx + 5, cy - 5))
        else:
            pygame.draw.lines(ekran, kolor, False, [(cx - 4, cy - 2), (cx, cy + 2), (cx + 4, cy - 2)])

    def _rysuj_na(self, ekran, r):
        czarny, bialy = (0, 0, 0), (255, 255, 255)
        pygame.draw.rect(ekran, (160, 160, 160), r, border_radius=8)
        pygame.draw.rect(ekran, bialy, r.inflate(-2, -2), border_radius=7)
        pygame.draw.rect(ekran, (240, 240, 240), (r.x + 1, r.bottom - 49, r.w - 2, 48),
                         border_bottom_left_radius=7, border_bottom_right_radius=7)
        # pasek tytułu: mała ikona, "Run", X
        self._ikona_run(ekran, r.x + 9, r.y + 8, 16)
        ekran.blit(self.ui.render("Run", True, czarny, bialy), (r.x + 31, r.y + 7))
        self._glif(ekran, self.ikony, "\uE8BB", r.right - 23, r.y + 15, czarny, bialy)
        # duża ikona i opis
        self._ikona_run(ekran, r.x + 14, r.y + 44, 32)
        for i, linia in enumerate(self.opis):
            ekran.blit(self.ui.render(linia, True, czarny, bialy), (r.x + 60, r.y + 46 + i * 16))
        # "Open:" i pole z listą rozwijaną
        p = self.pole(r)
        ekran.blit(self.ui.render("Open:", True, czarny, bialy), (r.x + 14, p.y + 3))
        pygame.draw.rect(ekran, bialy, p)
        pygame.draw.rect(ekran, (0, 120, 215), p, 1)           # pole ma fokus
        self._glif(ekran, self.male_ikony, "\uE70D", p.right - 10, p.centery, (90, 90, 90), bialy)
        ekran.blit(self.ui.render(self.tekst, True, czarny, bialy), (p.x + 4, p.y + 3))
        if self.czas % 1.06 < 0.53:
            kx = p.x + 4 + self.ui.size(self.tekst)[0]
            pygame.draw.line(ekran, czarny, (kx, p.y + 4), (kx, p.bottom - 5))
        # przyciski OK / Cancel / Browse...
        for i, napis in enumerate(self.przyciski):
            b = self.przycisk(i, r)
            if i == 0 and self.ok_wcisniety:
                wypelnienie, ramka = (204, 228, 247), (0, 84, 153)
            elif i == 0:
                wypelnienie, ramka = (253, 253, 253), (0, 103, 192)   # przycisk domyślny
            else:
                wypelnienie, ramka = (253, 253, 253), (208, 208, 208)
            pygame.draw.rect(ekran, wypelnienie, b, border_radius=4)
            pygame.draw.rect(ekran, ramka, b, 1, border_radius=4)
            t = self.ui.render(napis, True, czarny, wypelnienie)
            ekran.blit(t, t.get_rect(center=b.center))


def rysuj_klawisz(ekran, napisy, x, y, napis, wcisniety):
    """Klawisz klawiatury (Win albo R), który pająk wciska nogą."""
    w, h = 54, 46
    r = pygame.Rect(round(x - w / 2), round(y - h / 2), w, h)
    pygame.draw.rect(ekran, (25, 25, 28), r.move(0, 4), border_radius=6)        # bok klawisza
    gora = r.move(0, 3 if wcisniety else 0)
    pygame.draw.rect(ekran, (78, 78, 86) if wcisniety else (58, 58, 64), gora, border_radius=6)
    pygame.draw.rect(ekran, (150, 150, 160), gora, 1, border_radius=6)
    if napis == "Win":
        for i in range(2):
            for j in range(2):
                pygame.draw.rect(ekran, (0, 120, 215), (gora.centerx - 9 + i * 10, gora.centery - 9 + j * 10, 8, 8))
    else:
        napisy.pisz(ekran, napis, gora.centerx, gora.centery)
    return r.inflate(4, 14)


def rysuj_min(ekran, x, y):
    """Wyrwany przycisk pomniejszania."""
    r = pygame.Rect(round(x - 20), round(y - 14), 40, 28)
    pygame.draw.rect(ekran, (255, 255, 255), r)
    pygame.draw.rect(ekran, (90, 90, 90), r, 1)
    pygame.draw.line(ekran, (0, 0, 0), (r.centerx - 7, r.centery), (r.centerx + 7, r.centery), 2)
    return r


def rysuj_max(ekran, x, y):
    """Wyrwany przycisk powiększania."""
    r = pygame.Rect(round(x - 20), round(y - 14), 40, 28)
    pygame.draw.rect(ekran, (255, 255, 255), r)
    pygame.draw.rect(ekran, (90, 90, 90), r, 1)
    pygame.draw.rect(ekran, (0, 0, 0), (r.centerx - 6, r.centery - 6, 12, 12), 2)
    return r


def rysuj_x(ekran, x, y):
    """Wyrwany przycisk X z okna."""
    r = pygame.Rect(round(x - 20), round(y - 14), 40, 28)
    pygame.draw.rect(ekran, (255, 255, 255), r)
    pygame.draw.rect(ekran, (90, 90, 90), r, 1)
    cx, cy = r.center
    pygame.draw.line(ekran, (0, 0, 0), (cx - 6, cy - 6), (cx + 6, cy + 6), 2)
    pygame.draw.line(ekran, (0, 0, 0), (cx - 6, cy + 6), (cx + 6, cy - 6), 2)
    return r


class IkonaPliku:
    """Ikona pliku z ASCII artu, którą pająk może zjeść kawałek po kawałku."""

    def __init__(self, nazwa, napisy):
        self.napisy = napisy
        linie = IKONA_PLIKU + [nazwa.center(len(IKONA_PLIKU[0]))]
        self.znaki = [(kol, wiersz, z) for wiersz, l in enumerate(linie) for kol, z in enumerate(l) if z != " "]
        self.kolejnosc = list(range(len(self.znaki)))
        random.shuffle(self.kolejnosc)   # w jakiej kolejności znikają kawałki
        self.szer = max(len(l) for l in linie) * napisy.szer
        self.wys = len(linie) * napisy.wys
        self.x = self.y = 0.0
        self.zjedzone = 0.0

    def rect(self):
        return pygame.Rect(round(self.x - self.szer / 2), round(self.y - self.wys / 2), self.szer, self.wys)

    def rysuj(self, ekran):
        zostalo = set(self.kolejnosc[int(self.zjedzone * len(self.znaki)):])
        x0, y0 = self.x - self.szer / 2, self.y - self.wys / 2
        for i, (kol, wiersz, z) in enumerate(self.znaki):
            if i in zostalo:
                ekran.blit(self.napisy.znak(z, KOLOR_ZNAKOW),
                           (round(x0 + kol * self.napisy.szer), round(y0 + wiersz * self.napisy.wys)))
        return pygame.Rect(int(x0) - 1, int(y0) - 1, self.szer + self.napisy.szer + 4,
                           self.wys + self.napisy.czcionka.get_height())


# ---------------------------------------------------------------------------
# Myszka: odczyt, blokada i przechwytywanie kliknięć w pająka
# ---------------------------------------------------------------------------

# Lewy górny róg okna na pulpicie Windows. Przy kilku monitorach bywa ujemny
# (monitor po lewej ma x < 0), a my liczymy wszystko względem okna.
PRZESUNIECIE = [0, 0]


def monitory_systemu():
    """Prostokąty wszystkich monitorów we współrzędnych pulpitu Windows."""
    u = ctypes.windll.user32
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                              ctypes.POINTER(ctypes.wintypes.RECT), ctypes.c_ssize_t)
    wynik = []

    def zbierz(hmon, hdc, prost, dane):
        r = prost.contents
        wynik.append(pygame.Rect(r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1

    zwrotna = PROC(zbierz)
    u.EnumDisplayMonitors(None, None, zwrotna, 0)
    return wynik


def monitory():
    if TRYB_OKNA:
        return [pygame.Rect(0, 0, *ROZMIAR_OKNA)]
    try:
        wynik = monitory_systemu()
    except Exception:
        wynik = []
    if not wynik:
        u = ctypes.windll.user32
        wynik = [pygame.Rect(0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1))]
    return wynik


def pozycja_myszy():
    if TRYB_OKNA:
        return pygame.mouse.get_pos()
    pkt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pkt))
    return (pkt.x - PRZESUNIECIE[0], pkt.y - PRZESUNIECIE[1])


def przesun_mysz(dx, dy):
    """Jad: myszka sama odjeżdża (Ty dalej możesz nią ruszać)."""
    if TRYB_OKNA:
        return
    pkt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pkt))
    ctypes.windll.user32.SetCursorPos(pkt.x + dx, pkt.y + dy)


class Siec:
    """Pajęczyna z kropek. Można za nią pociągnąć - po kilku szarpnięciach się rozrywa."""

    PROG = 120          # o ile trzeba odciągnąć, żeby pękła

    def __init__(self, x, y, r, ramiona=11, kregi=6, potrzeba=3, promien_rwania=0.62):
        self.x, self.y, self.r = x, y, r
        self.potrzeba = potrzeba                      # ile szarpnięć, żeby zerwać do końca
        self.promien_rwania = promien_rwania
        self.ogromna = r > 250
        self._obraz = None                            # gotowa pajęczyna narysowana raz
        self.wezly = [(x, y)]
        for i in range(ramiona):
            a = 2 * math.pi * i / ramiona + random.uniform(-0.12, 0.12)
            dlugosc = r * random.uniform(0.85, 1.08)
            for j in range(1, kregi + 1):
                rr = dlugosc * j / kregi
                self.wezly.append((x + math.cos(a) * rr, y + math.sin(a) * rr))

        def nr(i, j):
            return 1 + (i % ramiona) * kregi + j - 1
        self.nici = []
        for i in range(ramiona):                      # najpierw promienie...
            poprz = 0
            for j in range(1, kregi + 1):
                self.nici.append((poprz, nr(i, j)))
                poprz = nr(i, j)
        for j in range(1, kregi + 1):                 # ...potem kręgi od środka
            for i in range(ramiona):
                self.nici.append((nr(i, j), nr(i + 1, j)))
        self.wszystkich = len(self.nici)
        self.utkane = 0.0
        self.chwyt = None                             # za który punkt ciągniesz
        self.pociag = (0.0, 0.0)
        self.rwania = 0

    def trafiona(self, x, y):
        """Czy punkt leży na nitce (reszta ekranu pod pajęczyną dalej normalnie klika)."""
        if math.hypot(x - self.x, y - self.y) > self.r * 1.15:
            return False
        for a, b in self.nici[:int(self.utkane)]:
            ax, ay = self.wezly[a]
            dx, dy = self.wezly[b][0] - ax, self.wezly[b][1] - ay
            k = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1)))
            if math.hypot(x - ax - dx * k, y - ay - dy * k) < 16:
                return True
        return False

    def punkt(self, i):
        x, y = self.wezly[i]
        if self.chwyt:
            w = max(0.0, 1 - math.hypot(x - self.chwyt[0], y - self.chwyt[1]) / (self.r * 1.1)) ** 2
            x, y = x + self.pociag[0] * w, y + self.pociag[1] * w
        return x, y

    def srodek_nici(self, nr):
        a, b = self.nici[min(nr, len(self.nici) - 1)]
        return ((self.wezly[a][0] + self.wezly[b][0]) / 2, (self.wezly[a][1] + self.wezly[b][1]) / 2)

    def rozerwij(self, x, y):
        """Rwie nici wokół punktu; zwraca środki zerwanych (lecą jak strzępy)."""
        zostaja, zerwane = [], []
        for nr, nic in enumerate(self.nici):
            sx, sy = self.srodek_nici(nr)
            if math.hypot(sx - x, sy - y) < self.r * self.promien_rwania:
                zerwane.append((sx, sy))
            else:
                zostaja.append(nic)
        self.nici = zostaja
        self.utkane = len(zostaja)
        self.rwania += 1
        self.chwyt, self.pociag = None, (0.0, 0.0)
        return zerwane

    def rysuj(self, ekran):
        gotowa = not self.chwyt and self.utkane >= len(self.nici)
        if gotowa and self._obraz and self._obraz[0] == len(self.nici):
            return ekran.blit(self._obraz[1], self._obraz[2], self._obraz[2])
        xs, ys = [], []
        if gotowa:                                    # rysujemy raz na osobnej kartce i zapamiętujemy
            cel, ekran = ekran, pygame.Surface(ekran.get_size())
            ekran.fill(KLUCZ)
            ekran.set_colorkey(KLUCZ)
        for a, b in self.nici[:int(self.utkane)]:
            ax, ay = self.punkt(a)
            bx, by = self.punkt(b)
            n = max(1, int(math.hypot(bx - ax, by - ay) / 5))
            for i in range(n + 1):
                pygame.draw.rect(ekran, (190, 194, 204),
                                 (int(ax + (bx - ax) * i / n), int(ay + (by - ay) * i / n), 2, 2))
            xs += (ax, bx)
            ys += (ay, by)
        if not xs:
            return None
        r = pygame.Rect(int(min(xs)) - 2, int(min(ys)) - 2, int(max(xs) - min(xs)) + 6, int(max(ys) - min(ys)) + 6)
        if gotowa:
            self._obraz = (len(self.nici), ekran, r)
            return cel.blit(ekran, r, r)
        return r


class Klatka:
    """Mała klatka dla pająka."""

    SZER, WYS = 320, 260

    def __init__(self, x, y):
        self.x, self.y = x, y

    def rect(self):
        return pygame.Rect(round(self.x - self.SZER / 2), round(self.y - self.WYS / 2), self.SZER, self.WYS)

    def rysuj_tyl(self, ekran):
        r = self.rect()
        pygame.draw.rect(ekran, (70, 62, 52), (r.x, r.bottom - 22, r.w, 22), border_radius=5)      # podłoga
        pygame.draw.rect(ekran, (120, 108, 90), (r.x + 6, r.bottom - 18, r.w - 12, 4))
        return r.inflate(4, 4)

    def rysuj_przod(self, ekran):
        r = self.rect()
        metal, jasny = (150, 156, 168), (215, 220, 230)
        for i in range(9):                                      # pręty
            x = r.x + 6 + i * (r.w - 16) // 8
            pygame.draw.rect(ekran, metal, (x, r.y + 16, 4, r.h - 36))
            pygame.draw.rect(ekran, jasny, (x, r.y + 16, 1, r.h - 36))
        pygame.draw.rect(ekran, metal, (r.x, r.y + 6, r.w, 14), border_radius=5)                   # dach
        pygame.draw.rect(ekran, jasny, (r.x + 4, r.y + 8, r.w - 8, 2))
        pygame.draw.circle(ekran, metal, (r.centerx, r.y - 4), 12, 4)                              # uchwyt
        return pygame.Rect(r.x - 2, r.y - 20, r.w + 4, r.h + 24)


def przecinaja_sie(a, b, c, d):
    """Czy odcinek a-b przecina odcinek c-d."""
    def strona(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return (strona(c, d, a) > 0) != (strona(c, d, b) > 0) and (strona(a, b, c) > 0) != (strona(a, b, d) > 0)


class Sciany:
    """Twoje linie (Ctrl+Alt + przeciąganie). Pająk szuka drogi naokoło po siatce."""

    KRATKA = 32
    ZAPAS = 520        # siatka sięga też poza ekran, żeby mógł wyjść i wrócić
    SASIEDZI = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))

    def __init__(self, szer, wys):
        self.linie = []            # każda to lista punktów
        self.x0 = self.y0 = -self.ZAPAS
        self.kolumn = int((szer + 2 * self.ZAPAS) // self.KRATKA) + 1
        self.wierszy = int((wys + 2 * self.ZAPAS) // self.KRATKA) + 1
        self.zablokowane = set()   # pary sąsiednich kratek, między którymi stoi ściana
        self.wersja = 0
        self._pamiec = None

    def zacznij(self, x, y):
        self.linie.append([(x, y)])

    def dodaj(self, x, y):
        if not self.linie:
            return
        a = self.linie[-1][-1]
        if math.dist(a, (x, y)) < 12:
            return
        b = (x, y)
        self.linie[-1].append(b)
        k = self.KRATKA
        for i in range(int((min(a[0], x) - self.x0) // k) - 1, int((max(a[0], x) - self.x0) // k) + 2):
            for j in range(int((min(a[1], y) - self.y0) // k) - 1, int((max(a[1], y) - self.y0) // k) + 2):
                p = self._srodek((i, j))
                for di, dj in self.SASIEDZI:
                    q = (i + di, j + dj)
                    if przecinaja_sie(p, self._srodek(q), a, b):
                        self.zablokowane.add(((i, j), q))
                        self.zablokowane.add((q, (i, j)))
        self.wersja += 1

    def wyczysc(self):
        self.linie, self.zablokowane = [], set()
        self.wersja += 1

    def przecina(self, a, b):
        lx, px = min(a[0], b[0]), max(a[0], b[0])
        gy, dy = min(a[1], b[1]), max(a[1], b[1])
        for linia in self.linie:
            for c, d in zip(linia, linia[1:]):
                if max(c[0], d[0]) < lx or min(c[0], d[0]) > px or max(c[1], d[1]) < gy or min(c[1], d[1]) > dy:
                    continue
                if przecinaja_sie(a, b, c, d):
                    return True
        return False

    def _srodek(self, c):
        return (self.x0 + (c[0] + 0.5) * self.KRATKA, self.y0 + (c[1] + 0.5) * self.KRATKA)

    def _widoczne(self, p):
        """Kratki przy punkcie, do których można z niego przejść."""
        i = max(1, min(self.kolumn - 2, int((p[0] - self.x0) // self.KRATKA)))
        j = max(1, min(self.wierszy - 2, int((p[1] - self.y0) // self.KRATKA)))
        wynik = [(i + di, j + dj) for di, dj in ((0, 0),) + self.SASIEDZI]
        return [c for c in wynik if not self.przecina(p, self._srodek(c))]

    def droga(self, skad, dokad):
        """Następny punkt, do którego iść, albo None, gdy nie ma przejścia."""
        starty, mety = set(self._widoczne(skad)), self._widoczne(dokad)
        klucz = (self.wersja, tuple(mety))
        if self._pamiec is None or self._pamiec[0] != klucz or (
                self._pamiec[2] is False and not (starty & self._pamiec[1].keys())):
            self._pamiec = None
        if self._pamiec is None or not (starty & self._pamiec[1].keys()):
            skad_do = {c: None for c in mety}       # kratka -> następna w stronę celu
            fala, koniec = list(mety), False
            while fala and not koniec:
                nowa = []
                for c in fala:
                    for di, dj in self.SASIEDZI:
                        n = (c[0] + di, c[1] + dj)
                        if (n in skad_do or not 0 <= n[0] < self.kolumn or not 0 <= n[1] < self.wierszy
                                or (c, n) in self.zablokowane):
                            continue
                        skad_do[n] = c
                        nowa.append(n)
                        if n in starty:
                            koniec = True
                fala = nowa
            self._pamiec = (klucz, skad_do, bool(starty & skad_do.keys()))
        skad_do = self._pamiec[1]
        wspolne = [c for c in starty if c in skad_do]
        if not wspolne:
            return None

        def dlugosc(c):
            n = 0
            while skad_do[c] is not None:
                c, n = skad_do[c], n + 1
            return n
        c = min(wspolne, key=lambda c: (dlugosc(c), math.dist(skad, self._srodek(c))))
        punkt = None
        for _ in range(8):                          # idź do najdalszego punktu, który widać
            q = self._srodek(c)
            if math.dist(skad, q) > 6 and not self.przecina(skad, q):
                punkt = q
            if skad_do[c] is None:
                break
            c = skad_do[c]
        return punkt or self._srodek(c)

    def rysuj(self, ekran):
        wynik = []
        for linia in self.linie:
            if len(linia) > 1:
                r = pygame.draw.lines(ekran, (80, 190, 255), False, linia, 5)
                wynik.append(r.inflate(8, 8))
        return wynik


def ustaw_mysz(x, y):
    """Przestawia kursor (bez zamykania go w miejscu)."""
    if TRYB_OKNA:
        pygame.mouse.set_pos((int(x), int(y)))
        return
    ctypes.windll.user32.SetCursorPos(int(x) + PRZESUNIECIE[0], int(y) + PRZESUNIECIE[1])


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.wintypes.DWORD), ("flags", ctypes.wintypes.DWORD),
                ("hwndActive", ctypes.c_void_p), ("hwndFocus", ctypes.c_void_p), ("hwndCapture", ctypes.c_void_p),
                ("hwndMenuOwner", ctypes.c_void_p), ("hwndMoveSize", ctypes.c_void_p),
                ("hwndCaret", ctypes.c_void_p), ("rcCaret", ctypes.wintypes.RECT)]


def gdzie_piszesz(okno):
    """(miejsce na ekranie, czy to pole z hasłem) dla okna, w którym właśnie piszesz."""
    if TRYB_OKNA:
        return None, False
    u = ctypes.windll.user32
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(info)
    watek = u.GetWindowThreadProcessId(ctypes.c_void_p(okno), None)
    if not u.GetGUIThreadInfo(watek, ctypes.byref(info)):
        return None, False
    haslo = False
    if info.hwndFocus:
        klasa = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(ctypes.c_void_p(info.hwndFocus), klasa, 64)
        styl = u.GetWindowLongW(ctypes.c_void_p(info.hwndFocus), -16)
        haslo = "edit" in klasa.value.lower() and bool(styl & 0x20)      # ES_PASSWORD
    miejsce = None
    if info.hwndCaret:
        pt = ctypes.wintypes.POINT(info.rcCaret.left, (info.rcCaret.top + info.rcCaret.bottom) // 2)
        u.ClientToScreen(ctypes.c_void_p(info.hwndCaret), ctypes.byref(pt))
        miejsce = (pt.x - PRZESUNIECIE[0], pt.y - PRZESUNIECIE[1])
    return miejsce, haslo


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.wintypes.WORD), ("wScan", ctypes.wintypes.WORD), ("dwFlags", ctypes.wintypes.DWORD),
                ("time", ctypes.wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT_KLAWISZ(ctypes.Structure):
    _fields_ = [("type", ctypes.wintypes.DWORD), ("ki", KEYBDINPUT), ("zapas", ctypes.c_byte * 8)]


def skasuj_znak():
    """Jedno naciśnięcie Backspace w aktywnym oknie."""
    if TRYB_OKNA:
        return
    dwa = (INPUT_KLAWISZ * 2)()
    for i, flagi in enumerate((0, 2)):          # wciśnij, puść
        dwa[i].type = 1
        dwa[i].ki = KEYBDINPUT(0x08, 0, flagi, 0, 0)
    ctypes.windll.user32.SendInput(2, dwa, ctypes.sizeof(INPUT_KLAWISZ))


def okna_na_wierzch(nakladka):
    """Okna otwarte przez pająka mają być nad innymi programami, a pająk nad nimi.

    Sama flaga "zawsze na wierzchu" nie wystarcza: Windows potrafi ją ustawić, a okno i tak
    zostawić pod aktywnym programem. Dlatego sprawdzamy prawdziwą kolejność okien."""
    if TRYB_OKNA or not OTWARTE_KONSOLE or not nakladka:
        return
    u = ctypes.windll.user32
    u.GetWindow.restype = ctypes.c_void_p
    u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    nasze = [o.hwnd for o in list(OTWARTE_KONSOLE) if o.hwnd]
    if not nasze:
        return
    bez_ruchu = 0x0001 | 0x0002 | 0x0010            # NOSIZE NOMOVE NOACTIVATE

    def na_gorze(h):
        return bool(u.GetWindowLongW(ctypes.c_void_p(h), -20) & 0x8)

    def nad(h):
        """(czy nad oknem leży jakieś zwykłe okno, czy jest nad nim pająk)"""
        zwykle = pajak_nad = False
        p = u.GetWindow(h, 3)                       # GW_HWNDPREV: kolejne okna wyżej
        for _ in range(1500):
            if not p:
                break
            if p == nakladka:
                pajak_nad = True
            elif u.IsWindowVisible(ctypes.c_void_p(p)) and not na_gorze(p):
                zwykle = True
            p = u.GetWindow(p, 3)
        return zwykle, pajak_nad

    if nad(nakladka)[0]:                            # pająk sam spadł pod jakieś okno
        for gdzie in (-2, -1):
            u.SetWindowPos(ctypes.c_void_p(nakladka), ctypes.c_void_p(gdzie), 0, 0, 0, 0, bez_ruchu)
    for okno in [o for o in list(OTWARTE_KONSOLE) if o.hwnd]:
        h = okno.hwnd
        if u.IsIconic(ctypes.c_void_p(h)):
            if not getattr(okno, "wraca_samo", True):
                continue                            # Eksplorator: zminimalizował go pająk (albo Ty) - ma tak zostać
            u.ShowWindow(ctypes.c_void_p(h), 4)     # SW_SHOWNOACTIVATE
        zwykle, pajak_nad = nad(h)
        if zwykle or not pajak_nad or not na_gorze(h):
            # wstaw dokładnie pod pająka (to jednocześnie robi okno "zawsze na wierzchu")
            u.SetWindowPos(ctypes.c_void_p(h), ctypes.c_void_p(nakladka), 0, 0, 0, 0, bez_ruchu)


def guid_z_tekstu(tekst):
    buf = (ctypes.c_ubyte * 16)()
    ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p("{%s}" % tekst), buf)
    return buf


def _com(obiekt, nr, *typy):
    """Metoda nr z tablicy obiektu COM."""
    tablica = ctypes.cast(obiekt, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *typy)(tablica[nr])


class Dzwiek:
    """Czy komputer właśnie coś gra (tylko poziom głośności - żadnego nagrywania)."""

    def __init__(self):
        self.miernik = None
        try:
            ole = ctypes.windll.ole32
            ole.CoInitialize(None)
            wylicz, urzadzenie, miernik = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
            if ole.CoCreateInstance(guid_z_tekstu("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                                    guid_z_tekstu("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(wylicz)):
                return
            if _com(wylicz, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(wylicz, 0, 1, ctypes.byref(urzadzenie)):
                return
            iid = guid_z_tekstu("C02216F6-8C67-4B5B-9D00-D008E73E0064")
            if _com(urzadzenie, 3, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)(
                    urzadzenie, iid, 23, None, ctypes.byref(miernik)):
                return
            self.miernik = miernik
        except Exception:
            pass

    def poziom(self):
        """Jak głośno jest teraz: 0..1."""
        if not self.miernik:
            return 0.0
        poziom = ctypes.c_float(0.0)
        if _com(self.miernik, 3, ctypes.c_void_p)(self.miernik, ctypes.byref(poziom)):
            return 0.0
        return poziom.value

    def gra(self):
        return self.poziom() > 0.002

    def zwolnij(self):
        if self.miernik:
            _com(self.miernik, 2)(self.miernik)            # Release
            self.miernik = None


def aktywne_okno():
    """(okno, tytuł, prostokąt) programu, z którego korzystasz, albo None (pulpit, pasek, okna pająka)."""
    if TRYB_OKNA:
        return None
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    h = u.GetForegroundWindow()
    if not h or h in [o.hwnd for o in OTWARTE_KONSOLE]:
        return None
    pid = ctypes.wintypes.DWORD()
    u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    klasa = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(ctypes.c_void_p(h), klasa, 64)
    if klasa.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        return None
    tytul = ctypes.create_unicode_buffer(200)
    u.GetWindowTextW(ctypes.c_void_p(h), tytul, 200)
    r = RECT()
    u.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
    prost = pygame.Rect(r.left - PRZESUNIECIE[0], r.top - PRZESUNIECIE[1], r.right - r.left, r.bottom - r.top)
    return h, re.sub(r"^\(\d+\)\s*", "", tytul.value), prost


class Ogladanie:
    """Pilnuje, czy od dłuższego czasu oglądasz jedną rzecz."""

    def __init__(self):
        self.dzwiek = None
        self.klucz = None
        self.prost = None
        self.czas = self.z_dzwiekiem = self.inne = 0.0
        self.pisane = 0
        self.od_probki = 0.0

    def probka(self):
        """(okno, tytuł, prostokąt, czy gra dźwięk)"""
        okno = aktywne_okno()
        if okno is None:
            return None
        if self.dzwiek is None:
            self.dzwiek = Dzwiek()
        return (*okno, self.dzwiek.gra())

    def aktualizuj(self, dt, litery):
        self.od_probki += dt
        self.pisane += litery
        if self.od_probki < 1.0:
            return
        krok, self.od_probki = self.od_probki, 0.0
        p = self.probka()
        if p is None or (p[0], p[1]) != self.klucz:
            self.inne += krok
            if self.klucz is not None and self.inne < 6:
                return                      # na chwilę kliknąłeś gdzie indziej
            if p is None:
                self.klucz = None
            else:
                self.klucz, self.prost = (p[0], p[1]), p[2]
            self.czas = self.z_dzwiekiem = self.inne = 0.0
            self.pisane = 0
            return
        self.inne = 0.0
        self.prost = p[2]
        self.czas += krok
        if p[3]:
            self.z_dzwiekiem += krok
        if self.pisane > 40:                # dużo piszesz - to praca, nie oglądanie
            self.czas = self.z_dzwiekiem = 0.0
            self.pisane = 0

    def oglada(self, monitory):
        if self.klucz is None or self.czas < OGLADANIE:
            return False
        pelny = any(self.prost.contains(m) and self.prost.w <= m.w + 4 and self.prost.h <= m.h + 4 for m in monitory)
        return pelny or self.z_dzwiekiem > self.czas * 0.5


def rysuj_popcorn(ekran, x, y):
    """Kubełek popcornu w paski."""
    x, y = int(x), int(y)
    pygame.draw.polygon(ekran, (200, 45, 45), [(x - 24, y - 8), (x + 24, y - 8), (x + 17, y + 34), (x - 17, y + 34)])
    for i in (-14, 0, 14):
        pygame.draw.line(ekran, (245, 245, 245), (x + i, y - 7), (x + int(i * 0.72), y + 32), 6)
    for dx, dy in ((-18, -11), (-7, -16), (6, -14), (18, -11), (-12, -22), (1, -25), (12, -21), (0, -10)):
        pygame.draw.circle(ekran, (255, 232, 150), (x + dx, y + dy), 8)
        pygame.draw.circle(ekran, (255, 250, 220), (x + dx - 2, y + dy - 2), 3)
    return pygame.Rect(x - 30, y - 36, 62, 74)


def dodaj_literowke(polecenie):
    """Jak człowiek: zły klawisz obok, pisze dalej, zauważa, cofa Backspace'em i poprawia."""
    if any(c in polecenie for c in "\x08\x18\t") or len(polecenie) < 8:
        return polecenie
    sasiedzi = {"q": "wa", "w": "qes", "e": "wrd", "r": "etf", "t": "ryg", "y": "tuh", "u": "yij", "i": "uok",
                "o": "ipl", "p": "ol", "a": "sqz", "s": "adw", "d": "sfe", "f": "dgr", "g": "fht", "h": "gjy",
                "j": "hku", "k": "jli", "l": "kop", "z": "xa", "x": "zc", "c": "xv", "v": "cb", "b": "vn",
                "n": "bm", "m": "n"}
    miejsca = [i for i in range(2, min(len(polecenie), 32)) if polecenie[i].lower() in sasiedzi
               and polecenie[i - 1].isalpha()]
    if not miejsca:
        return polecenie
    i = random.choice(miejsca)
    zly = random.choice(sasiedzi[polecenie[i].lower()])
    dalej = polecenie[i + 1:i + 1 + random.randint(0, 2)]
    return polecenie[:i] + zly + dalej + "\x08" * (1 + len(dalej)) + polecenie[i:]


def zablokuj_mysz(x, y):
    """Stawia kursor w (x, y) i zamyka go tam - użytkownik nie może nim ruszyć."""
    x, y = int(round(x)), int(round(y))
    if TRYB_OKNA:
        pygame.mouse.set_pos((x, y))
        return
    x, y = x + PRZESUNIECIE[0], y + PRZESUNIECIE[1]
    u = ctypes.windll.user32
    u.SetCursorPos(x, y)
    prost = ctypes.wintypes.RECT(x, y, x + 1, y + 1)
    u.ClipCursor(ctypes.byref(prost))


def odblokuj_mysz():
    if sys.platform == "win32":
        ctypes.windll.user32.ClipCursor(None)


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", ctypes.wintypes.POINT), ("mouseData", ctypes.wintypes.DWORD),
                ("flags", ctypes.wintypes.DWORD), ("time", ctypes.wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class Wejscie:
    """Kliknięcia myszką w pająka albo w ikonę.

    Okno na pulpicie przepuszcza kliknięcia, więc na pulpicie słuchamy myszki
    hakiem systemowym (we własnym wątku). Kliknięcia w "strefy" (pająk, ikona)
    zatrzymujemy, żeby nie poszły do pulpitu pod spodem; resztę przepuszczamy.
    """

    def __init__(self):
        self.strefy = []               # funkcje (x, y) -> bool
        self.kolejka = []              # ("down"/"up", x, y)
        self.trzymany = False          # lewy przycisk wciśnięty w strefie i jeszcze nie puszczony
        self.prawy = None              # (x, y, czas) ostatniego kliknięcia prawym przyciskiem
        self.ostatni_klik = None       # (x, y, czas) ostatniego kliknięcia lewym (kliknięcie przechodzi dalej)
        self.proba = 0.0               # kiedy ostatnio próbowałeś pisać w oknie pająka
        self.rysunek = []              # ("start"/"punkt"/"wyczysc", x, y) - ściany
        self.rysuje = False
        self.litera = None             # (ostatnia literka, kiedy, w którym oknie) - tylko w pamięci
        self.ile_liter = 0             # tylko licznik (czy dużo piszesz)
        self._watek = None
        self._id_watku = None

    def w_strefie(self, x, y):
        return any(f(x, y) for f in self.strefy)

    def start(self):
        if TRYB_OKNA:
            return
        self._watek = threading.Thread(target=self._petla_haka, daemon=True)
        self._watek.start()

    def _petla_haka(self):
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM)
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, ctypes.wintypes.DWORD]
        u.SetWindowsHookExW.restype = ctypes.c_void_p
        u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
        u.CallNextHookEx.restype = ctypes.c_ssize_t
        u.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        u.GetMessageW.argtypes = [ctypes.POINTER(ctypes.wintypes.MSG), ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        k.GetModuleHandleW.restype = ctypes.c_void_p

        u.GetForegroundWindow.restype = ctypes.c_void_p
        u.WindowFromPoint.restype = ctypes.c_void_p
        u.WindowFromPoint.argtypes = [ctypes.wintypes.POINT]
        u.GetAncestor.restype = ctypes.c_void_p
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]

        def okna_pajaka():
            # (Eksplorator plików to Twój zwykły program - w nim klawiatura działa normalnie)
            return [o.hwnd for o in list(OTWARTE_KONSOLE) if o.hwnd and getattr(o, "blokada", True)]

        # ESC, Win, Alt, Tab, głośność/multimedia i PrintScreen zawsze działają
        PRZEPUSZCZANE = {0x1B, 0x5B, 0x5C, 0x12, 0xA4, 0xA5, 0x09, 0x2C} | set(range(0xAD, 0xB8))

        def klawiatura(n, w, l):
            # blokuje klawisze TYLKO, gdy aktywne jest okno otwarte przez pająka; niczego nie zapisuje
            # na dysk - pamięta wyłącznie jedną, ostatnią literkę (którą może ukraść)
            try:
                if n == 0 and w in (0x100, 0x104):
                    dane = ctypes.cast(l, ctypes.POINTER(ctypes.wintypes.DWORD))
                    kod = dane[0]
                    if not dane[2] & 0x10:             # nie liczą się klawisze wysłane przez programy
                        self._zapamietaj_litere(u, kod, okna_pajaka())
                    z_win = (u.GetAsyncKeyState(0x5B) | u.GetAsyncKeyState(0x5C)) & 0x8000
                    if kod not in PRZEPUSZCZANE and not z_win and u.GetForegroundWindow() in okna_pajaka():
                        self.proba = time.time()
                        return 1
            except Exception:
                pass
            return u.CallNextHookEx(None, n, w, l)

        def wcisniete_ctrl_alt():
            return u.GetAsyncKeyState(0x11) & 0x8000 and u.GetAsyncKeyState(0x12) & 0x8000

        prawy_polkniety = [False]

        def obsluga(n, w, l):
            try:
                if n == 0 and (self.rysuje or w in (0x201, 0x204) or (w == 0x205 and prawy_polkniety[0])):
                    info = ctypes.cast(l, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    x, y = info.pt.x - PRZESUNIECIE[0], info.pt.y - PRZESUNIECIE[1]
                    if w in (0x201, 0x204):
                        self.litera = None                   # kliknięcie przenosi kursor tekstu
                    if w == 0x201 and wcisniete_ctrl_alt():
                        self.rysuje = True
                        self.rysunek.append(("start", x, y))
                        return 1
                    if self.rysuje and w == 0x200:
                        self.rysunek.append(("punkt", x, y))
                    if self.rysuje and w == 0x202:
                        self.rysuje = False
                        return 1
                    if w == 0x204 and wcisniete_ctrl_alt():
                        prawy_polkniety[0] = True
                        self.rysunek.append(("wyczysc", x, y))
                        return 1
                    if w == 0x205 and prawy_polkniety[0]:
                        prawy_polkniety[0] = False
                        return 1
                if n == 0 and w in (0x204, 0x205, 0x207, 0x208) and OTWARTE_KONSOLE:
                    # prawy / środkowy przycisk w oknie pająka wklejałby tekst - też zablokowane
                    pt = ctypes.cast(l, ctypes.POINTER(MSLLHOOKSTRUCT)).contents.pt
                    h = u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(pt.x, pt.y)), 2)
                    if h in okna_pajaka():
                        self.proba = time.time()
                        return 1
                if n == 0 and w in (0x201, 0x202, 0x204):   # lewy: wciśnięty / puszczony, prawy: wciśnięty
                    info = ctypes.cast(l, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    x, y = info.pt.x - PRZESUNIECIE[0], info.pt.y - PRZESUNIECIE[1]
                    if w == 0x204:
                        self.prawy = (x, y, time.time())     # tu jest plik, który może dostać pająk
                    if w == 0x201:
                        self.ostatni_klik = (x, y, time.time())
                    if w == 0x201 and self.w_strefie(x, y):
                        self.trzymany = True
                        self.kolejka.append(("down", x, y))
                        return 1                             # nie idzie do pulpitu
                    if w == 0x202 and self.trzymany:
                        self.trzymany = False
                        self.kolejka.append(("up", x, y))
                        return 1
            except Exception:
                pass
            return u.CallNextHookEx(None, n, w, l)

        self._obsluga = HOOKPROC(obsluga)                    # trzymamy referencję!
        self._id_watku = k.GetCurrentThreadId()
        hak = u.SetWindowsHookExW(14, self._obsluga, k.GetModuleHandleW(None), 0)   # WH_MOUSE_LL
        self._klawiatura = HOOKPROC(klawiatura)
        hak_klawiatury = u.SetWindowsHookExW(13, self._klawiatura, k.GetModuleHandleW(None), 0)  # WH_KEYBOARD_LL
        msg = ctypes.wintypes.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        if hak:
            u.UnhookWindowsHookEx(hak)
        if hak_klawiatury:
            u.UnhookWindowsHookEx(hak_klawiatury)

    def _zapamietaj_litere(self, u, kod, okna_pajaka):
        if kod in (0x10, 0xA0, 0xA1, 0x14):          # Shift, CapsLock
            return
        inne = any(u.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, 0x5B, 0x5C))
        okno = u.GetForegroundWindow()
        if 0x41 <= kod <= 0x5A and not inne and okno not in okna_pajaka:
            duza = bool(u.GetAsyncKeyState(0x10) & 0x8000) != bool(u.GetKeyState(0x14) & 1)
            self.litera = (chr(kod) if duza else chr(kod + 32), time.time(), okno)
            self.ile_liter += 1
        else:
            self.litera = None

    def stop(self):
        if self._id_watku:
            ctypes.windll.user32.PostThreadMessageW(self._id_watku, 0x12, 0, 0)   # WM_QUIT
            self._watek.join(1)
            self._id_watku = None

    def zdarzenia(self, zdarzenia_pygame):
        """Kliknięcia z tej klatki."""
        if TRYB_OKNA:
            mody = pygame.key.get_mods()
            sciana = mody & pygame.KMOD_CTRL and mody & pygame.KMOD_ALT
            for zd in zdarzenia_pygame:
                if sciana and zd.type == pygame.MOUSEBUTTONDOWN:
                    self.rysuje = zd.button == 1
                    self.rysunek.append(("start" if zd.button == 1 else "wyczysc", *zd.pos))
                    continue
                if self.rysuje:
                    if zd.type == pygame.MOUSEMOTION:
                        self.rysunek.append(("punkt", *zd.pos))
                    elif zd.type == pygame.MOUSEBUTTONUP:
                        self.rysuje = False
                    continue
                if zd.type == pygame.MOUSEBUTTONDOWN and zd.button == 1:
                    self.ostatni_klik = (*zd.pos, time.time())
                if zd.type == pygame.MOUSEBUTTONDOWN and zd.button == 3:
                    self.prawy = (*zd.pos, time.time())
                if zd.type == pygame.MOUSEBUTTONDOWN and zd.button == 1 and self.w_strefie(*zd.pos):
                    self.trzymany = True
                    self.kolejka.append(("down", *zd.pos))
                elif zd.type == pygame.MOUSEBUTTONUP and zd.button == 1 and self.trzymany:
                    self.trzymany = False
                    self.kolejka.append(("up", *zd.pos))
        wynik, self.kolejka = self.kolejka, []
        return wynik


# ---------------------------------------------------------------------------
# Okno na cały pulpit (Windows)
# ---------------------------------------------------------------------------

def wlacz_dpi():
    """Żeby okno miało prawdziwy rozmiar ekranu przy skalowaniu 125% / 150%."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def zrob_okno_przezroczyste(obszar):
    """Kolor KLUCZ staje się przezroczysty, okno jest na wierzchu i nie łapie kliknięć."""
    hwnd = pygame.display.get_wm_info().get("window")
    if not hwnd:
        return False
    u = ctypes.windll.user32
    u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.GetWindowLongW.restype = ctypes.c_long
    u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    u.SetLayeredWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_ubyte, ctypes.c_uint32]
    u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
    GWL_EXSTYLE = -20
    WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x80000, 0x20, 0x80
    WS_EX_TOPMOST, WS_EX_NOACTIVATE = 0x8, 0x08000000
    styl = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
    u.SetWindowLongW(hwnd, GWL_EXSTYLE, styl | WS_EX_LAYERED | WS_EX_TRANSPARENT
                     | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE)
    r, g, b = KLUCZ
    u.SetLayeredWindowAttributes(hwnd, r | (g << 8) | (b << 16), 0, 0x1)  # LWA_COLORKEY
    HWND_TOPMOST = ctypes.c_void_p(-1)
    # okno na wszystkie monitory naraz
    u.SetWindowPos(hwnd, HWND_TOPMOST, obszar.x, obszar.y, obszar.w, obszar.h, 0x10)  # NOACTIVATE
    return True


def wcisniety_esc():
    if sys.platform == "win32" and not TRYB_OKNA:
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    return False


def wczytaj_karton(nazwa):
    obraz = pygame.image.load(os.path.join(FOLDER, "assets", nazwa)).convert_alpha()
    w, h = obraz.get_size()
    obraz = pygame.transform.scale(obraz, (w * SKALA_KARTONU, h * SKALA_KARTONU))
    if not TRYB_OKNA:
        # na pulpicie nie ma półprzezroczystości - piksele albo są, albo ich nie ma
        maska = pygame.mask.from_surface(obraz, 128)
        obraz = maska.to_surface(setsurface=obraz.copy(), unsetcolor=(0, 0, 0, 0))
    return obraz


def wolna_nazwa(folder):
    """spider.txt, a jeśli już jest - spider_2.txt, spider_3.txt... (nigdy nie nadpisujemy)."""
    nazwa, i = NAZWA_PLIKU + ".txt", 1
    while os.path.exists(os.path.join(folder, nazwa)):
        i += 1
        nazwa = f"{NAZWA_PLIKU}_{i}.txt"
    return nazwa


# ---------------------------------------------------------------------------
# Karmienie: "Feed spider" w menu prawego przycisku, prawdziwe ikony plików, Kosz
# ---------------------------------------------------------------------------

KLUCZ_MENU = r"Software\Classes\*\shell\SpiderFromBoxFeed"
KLUCZ_MENU_PULPITU = r"Software\Classes\DesktopBackground\Shell\SpiderFromBoxTrap"
KLUCZ_MENU_KLATKI = r"Software\Classes\DesktopBackground\Shell\SpiderFromBoxCage"
KLUCZ_MENU_MUCHY = r"Software\Classes\DesktopBackground\Shell\SpiderFromBoxFly"
UKRYTE = {}   # pliki, które pająk trzyma w pysku (ukryte na pulpicie): ścieżka -> stare atrybuty


def zrob_ikone_menu(kropki):
    """Mała ikona pająka do menu (plik .ico z obrazkiem PNG w środku)."""
    try:
        w = max(x for x, _ in kropki) + 1
        h = max(y for _, y in kropki) + 1
        duzy = pygame.Surface((w * 2, h * 2), pygame.SRCALPHA)
        for x, y in kropki:
            pygame.draw.rect(duzy, (235, 235, 235, 255), (x * 2, y * 2, 2, 2))
        skala = 30 / max(w * 2, h * 2)
        maly = pygame.transform.smoothscale(duzy, (max(1, round(w * 2 * skala)), max(1, round(h * 2 * skala))))
        cien = maly.copy()
        cien.fill((40, 40, 40, 255), special_flags=pygame.BLEND_RGBA_MULT)
        ikona = pygame.Surface((32, 32), pygame.SRCALPHA)
        x0, y0 = (32 - maly.get_width()) // 2, (32 - maly.get_height()) // 2
        ikona.blit(cien, (x0 + 1, y0 + 1))
        ikona.blit(maly, (x0, y0))
        return zapisz_ikone(ikona, "spider.ico")
    except Exception:
        return None


def zapisz_ikone(ikona, nazwa):
    """Zapisuje obrazek 32x32 jako plik .ico (z PNG w środku)."""
    bufor = io.BytesIO()
    pygame.image.save(ikona, bufor, "ikona.png")
    png = bufor.getvalue()
    os.makedirs(FOLDER_DANYCH, exist_ok=True)
    sciezka = os.path.join(FOLDER_DANYCH, nazwa)
    with open(sciezka, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 32, 32, 0, 0, 1, 32, len(png), 22) + png)
    return sciezka


def zrob_ikone_kartonu():
    try:
        obraz = pygame.image.load(os.path.join(FOLDER, "assets", "box_closed.png"))
        skala = 30 / max(obraz.get_size())
        maly = pygame.transform.smoothscale(obraz.convert_alpha(), (max(1, round(obraz.get_width() * skala)),
                                                                    max(1, round(obraz.get_height() * skala))))
        ikona = pygame.Surface((32, 32), pygame.SRCALPHA)
        ikona.blit(maly, maly.get_rect(center=(16, 16)))
        return zapisz_ikone(ikona, "box.ico")
    except Exception:
        return None


def zarejestruj_menu(ikona=None, ikona_kartonu=None):
    """Dodaje "Feed spider" (prawy przycisk na pliku) i "Put out a spider box" (prawy przycisk
    na pulpicie) do menu - tylko dla tego użytkownika i tylko dopóki pająk żyje."""
    import winreg
    tu = PROGRAM
    wpisy = [(KLUCZ_MENU, "Feed spider", ikona, f'"{pythonw()}" "{tu}" --feed "%1"'),
             (KLUCZ_MENU_PULPITU, "Put out a spider box", ikona_kartonu, f'"{pythonw()}" "{tu}" --box'),
             (KLUCZ_MENU_KLATKI, "Put out a spider cage", ikona, f'"{pythonw()}" "{tu}" --cage'),
             (KLUCZ_MENU_MUCHY, "Release a fly", ikona, f'"{pythonw()}" "{tu}" --fly')]
    try:
        for klucz, napis, ik, polecenie in wpisy:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, klucz) as k:
                winreg.SetValueEx(k, "MUIVerb", 0, winreg.REG_SZ, napis)
                if ik:
                    winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, ik)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, klucz + r"\command") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, polecenie)
        return True
    except OSError:
        return False


def wyrejestruj_menu():
    import winreg
    for klucz in (KLUCZ_MENU + r"\command", KLUCZ_MENU, KLUCZ_MENU_PULPITU + r"\command", KLUCZ_MENU_PULPITU,
                  KLUCZ_MENU_KLATKI + r"\command", KLUCZ_MENU_KLATKI,
                  KLUCZ_MENU_MUCHY + r"\command", KLUCZ_MENU_MUCHY):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, klucz)
        except OSError:
            pass


def odbierz_karmienie():
    """Pliki, które ktoś dał pająkowi przez menu "Feed spider" (najwyżej sprzed 2 minut)."""
    wynik = []
    try:
        pliki = sorted(f for f in os.listdir(KOLEJKA_KARMIENIA) if f.endswith(".json"))
    except OSError:
        return wynik
    for nazwa in pliki:
        sciezka = os.path.join(KOLEJKA_KARMIENIA, nazwa)
        try:
            with open(sciezka, encoding="utf-8") as f:
                zad = json.load(f)
            os.remove(sciezka)
        except (OSError, ValueError):
            continue
        if time.time() - zad.get("t", 0) < 120 and (zad.get("path") or zad.get("typ") in ("box", "cage", "fly")):
            wynik.append(zad)
    return wynik


def czy_mozna_zjesc(sciezka):
    """None, jeśli pająk może zjeść plik; inaczej powód (po angielsku, do konsoli)."""
    if not os.path.isfile(sciezka):
        return "it's not a file"
    pelna = os.path.normcase(os.path.abspath(sciezka))
    for chroniony in (FOLDER, FOLDER_DANYCH):
        if pelna.startswith(os.path.normcase(os.path.abspath(chroniony)) + os.sep):
            return "that's one of the spider's own files"
    dysk = os.path.splitdrive(os.path.abspath(sciezka))[0] + "\\"
    if sys.platform == "win32" and ctypes.windll.kernel32.GetDriveTypeW(dysk) != 3:   # DRIVE_FIXED
        return "it's not on a local drive (there's no Recycle Bin there)"
    return None


def odswiez_powloke(sciezka):
    """Mówi Eksploratorowi, że plik się zmienił (żeby od razu zniknął / wrócił na pulpicie)."""
    try:
        ctypes.windll.shell32.SHChangeNotify(0x00002000, 0x0005, ctypes.c_wchar_p(sciezka), None)
    except Exception:
        pass


def ukryj_plik(sciezka):
    """Pająk bierze plik do pyska: plik dostaje atrybut "ukryty" i znika z pulpitu."""
    k = ctypes.windll.kernel32
    k.GetFileAttributesW.restype = ctypes.wintypes.DWORD
    atrybuty = k.GetFileAttributesW(sciezka)
    if atrybuty == 0xFFFFFFFF or not k.SetFileAttributesW(sciezka, atrybuty | 0x2):
        return False
    UKRYTE[sciezka] = atrybuty
    odswiez_powloke(sciezka)
    return True


def odkryj_plik(sciezka):
    atrybuty = UKRYTE.pop(sciezka, None)
    if atrybuty is not None:
        ctypes.windll.kernel32.SetFileAttributesW(sciezka, atrybuty)
        odswiez_powloke(sciezka)


def polozenie_kosza():
    """Gdzie na pulpicie leży ikona Kosza (prostokąt na ekranie) albo None, jeśli jej tam nie ma.
    Pyta listę ikon pulpitu w Eksploratorze (pamięć jego procesu, tylko do odczytu pozycji)."""
    if sys.platform != "win32":
        return None
    W = ctypes.wintypes
    u, k, sh = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.shell32
    u.FindWindowExW.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    u.SendMessageW.restype = ctypes.c_ssize_t
    u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    k.OpenProcess.restype = ctypes.c_void_p
    k.VirtualAllocEx.restype = ctypes.c_void_p
    k.VirtualAllocEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, W.DWORD, W.DWORD]
    k.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    k.WriteProcessMemory.argtypes = k.ReadProcessMemory.argtypes
    k.VirtualFreeEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, W.DWORD]
    lista = None
    for klasa in ("Progman", "WorkerW"):
        h = None
        while not lista:
            h = u.FindWindowExW(None, h, klasa, None)
            if not h:
                break
            widok = u.FindWindowExW(h, None, "SHELLDLL_DefView", None)
            if widok:
                lista = u.FindWindowExW(widok, None, "SysListView32", None)
    if not lista:
        return None
    # jak nazywa się Kosz w tym Windowsie ("Kosz", "Recycle Bin"...)
    pidl = ctypes.c_void_p()
    sh.SHParseDisplayName(ctypes.c_wchar_p("::{645FF040-5081-101B-9F08-00AA002F954E}"), None, ctypes.byref(pidl), 0, None)
    info = SHFILEINFOW()
    sh.SHGetFileInfoW.argtypes = [ctypes.c_void_p, W.DWORD, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
    sh.SHGetFileInfoW(pidl, 0, ctypes.byref(info), ctypes.sizeof(info), 0x8 | 0x200)   # PIDL | DISPLAYNAME
    ctypes.windll.ole32.CoTaskMemFree(pidl)
    nazwa = info.szDisplayName or "Recycle Bin"

    class LVITEMW(ctypes.Structure):
        _fields_ = [("mask", ctypes.c_uint), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                    ("state", ctypes.c_uint), ("stateMask", ctypes.c_uint), ("pszText", ctypes.c_uint64),
                    ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", ctypes.c_ssize_t),
                    ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int), ("cColumns", ctypes.c_uint),
                    ("puColumns", ctypes.c_uint64), ("piColFmt", ctypes.c_uint64), ("iGroup", ctypes.c_int)]
    pid = W.DWORD()
    u.GetWindowThreadProcessId(ctypes.c_void_p(lista), ctypes.byref(pid))
    proces = ctypes.c_void_p(k.OpenProcess(0x8 | 0x10 | 0x20, False, pid.value))
    if not proces:
        return None
    pamiec = k.VirtualAllocEx(proces, None, 4096, 0x3000, 0x04)
    wynik = None
    try:
        for i in range(u.SendMessageW(lista, 0x1004, 0, 0)):          # LVM_GETITEMCOUNT
            el = LVITEMW()
            el.pszText, el.cchTextMax = pamiec + 1024, 260
            k.WriteProcessMemory(proces, pamiec, ctypes.byref(el), ctypes.sizeof(el), None)
            u.SendMessageW(lista, 0x1073, i, pamiec)                    # LVM_GETITEMTEXTW
            tekst = ctypes.create_unicode_buffer(260)
            k.ReadProcessMemory(proces, pamiec + 1024, tekst, 520, None)
            if tekst.value != nazwa:
                continue
            r = RECT(0, 0, 0, 0)                                        # LVIR_BOUNDS
            k.WriteProcessMemory(proces, pamiec + 2048, ctypes.byref(r), 16, None)
            u.SendMessageW(lista, 0x100E, i, pamiec + 2048)             # LVM_GETITEMRECT
            k.ReadProcessMemory(proces, pamiec + 2048, ctypes.byref(r), 16, None)
            pt = W.POINT(r.left, r.top)
            u.ClientToScreen(ctypes.c_void_p(lista), ctypes.byref(pt))
            wynik = (pt.x, pt.y, r.right - r.left, r.bottom - r.top)
            break
    finally:
        k.VirtualFreeEx(proces, ctypes.c_void_p(pamiec), 0, 0x8000)
        k.CloseHandle(proces)
    return wynik


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", ctypes.c_int),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]


def do_kosza(sciezka):
    """Przenosi plik do Kosza (można go stamtąd przywrócić). True, jeśli się udało."""
    # FO_DELETE z FOF_ALLOWUNDO (Kosz), bez pytania - ale z ostrzeżeniem, gdyby Kosz nie mógł go przyjąć
    op = SHFILEOPSTRUCTW(None, 3, sciezka + "\0", None, 0x4 | 0x10 | 0x40 | 0x400 | 0x4000, 0, None, None)
    wynik = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return wynik == 0 and not op.fAnyOperationsAborted and not os.path.exists(sciezka)


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", ctypes.c_void_p), ("iIcon", ctypes.c_int), ("dwAttributes", ctypes.wintypes.DWORD),
                ("szDisplayName", ctypes.c_wchar * 260), ("szTypeName", ctypes.c_wchar * 80)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.wintypes.DWORD), ("Data2", ctypes.wintypes.WORD),
                ("Data3", ctypes.wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", ctypes.wintypes.WORD), ("biBitCount", ctypes.wintypes.WORD),
                ("biCompression", ctypes.wintypes.DWORD), ("biSizeImage", ctypes.wintypes.DWORD),
                ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", ctypes.wintypes.DWORD), ("biClrImportant", ctypes.wintypes.DWORD)]


def _ikona_na_bajty(hicon, rozmiar, tlo):
    """Rysuje ikonę na bitmapie wypełnionej bajtem tlo; zwraca piksele BGRA."""
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    g.CreateCompatibleDC.restype = ctypes.c_void_p
    g.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
                                   ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.wintypes.DWORD]
    g.CreateDIBSection.restype = ctypes.c_void_p
    g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    g.SelectObject.restype = ctypes.c_void_p
    g.DeleteObject.argtypes = [ctypes.c_void_p]
    g.DeleteDC.argtypes = [ctypes.c_void_p]
    u.DrawIconEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int,
                             ctypes.c_int, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
    naglowek = BITMAPINFOHEADER(40, rozmiar, -rozmiar, 1, 32, 0, 0, 0, 0, 0, 0)
    dc = g.CreateCompatibleDC(None)
    bity = ctypes.c_void_p()
    bitmapa = g.CreateDIBSection(dc, ctypes.byref(naglowek), 0, ctypes.byref(bity), None, 0)
    stara = g.SelectObject(dc, bitmapa)
    ctypes.memset(bity.value, tlo, rozmiar * rozmiar * 4)
    u.DrawIconEx(dc, 0, 0, hicon, rozmiar, rozmiar, 0, None, 0x3)   # DI_NORMAL
    dane = ctypes.string_at(bity.value, rozmiar * rozmiar * 4)
    g.SelectObject(dc, stara)
    g.DeleteObject(bitmapa)
    g.DeleteDC(dc)
    return dane


def _ikona_na_powierzchnie(hicon, rozmiar):
    czarne = _ikona_na_bajty(hicon, rozmiar, 0)
    piksele = bytearray(rozmiar * rozmiar * 4)
    if any(czarne[3::4]):
        # ikona z kanałem alfa (kolory są przemnożone przez alfę)
        for i in range(0, len(czarne), 4):
            a = czarne[i + 3]
            if a:
                piksele[i] = min(255, czarne[i + 2] * 255 // a)
                piksele[i + 1] = min(255, czarne[i + 1] * 255 // a)
                piksele[i + 2] = min(255, czarne[i] * 255 // a)
                piksele[i + 3] = a
    else:
        # stara ikona z maską: tam, gdzie na czarnym i białym tle wyszło to samo, jest ikona
        biale = _ikona_na_bajty(hicon, rozmiar, 255)
        for i in range(0, len(czarne), 4):
            if czarne[i:i + 3] == biale[i:i + 3]:
                piksele[i:i + 4] = bytes((czarne[i + 2], czarne[i + 1], czarne[i], 255))
    return pygame.image.frombuffer(bytes(piksele), (rozmiar, rozmiar), "RGBA").copy()


def ikona_pliku(sciezka, rozmiar=48):
    """Prawdziwa ikona pliku z Windows (taka jak na pulpicie) albo None."""
    sciezka = os.path.normpath(os.path.abspath(sciezka))
    try:
        sh = ctypes.windll.shell32
        ctypes.windll.ole32.CoInitialize(None)
        info = SHFILEINFOW()
        sh.SHGetFileInfoW.argtypes = [ctypes.c_wchar_p, ctypes.wintypes.DWORD, ctypes.POINTER(SHFILEINFOW),
                                      ctypes.c_uint, ctypes.c_uint]
        sh.SHGetFileInfoW.restype = ctypes.c_size_t
        if not sh.SHGetFileInfoW(sciezka, 0, ctypes.byref(info), ctypes.sizeof(info), 0x4000):  # SYSICONINDEX
            return None
        iid = GUID(0x46EB5926, 0x582E, 0x4017, (ctypes.c_ubyte * 8)(0x9F, 0xDF, 0xE8, 0x99, 0x8D, 0xAA, 0x09, 0x50))
        lista = ctypes.c_void_p()
        sh.SHGetImageList.argtypes = [ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        if sh.SHGetImageList(2, ctypes.byref(iid), ctypes.byref(lista)) != 0 or not lista.value:  # 48 x 48
            return None
        tablica = ctypes.cast(lista, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        pobierz = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                     ctypes.POINTER(ctypes.c_void_p))(tablica[10])     # IImageList::GetIcon
        zwolnij = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(tablica[2])      # IUnknown::Release
        hicon = ctypes.c_void_p()
        wynik = pobierz(lista, info.iIcon, 0x1, ctypes.byref(hicon))
        zwolnij(lista)
        if wynik != 0 or not hicon.value:
            return None
        try:
            pow = _ikona_na_powierzchnie(hicon.value, 48)
        finally:
            ctypes.windll.user32.DestroyIcon.argtypes = [ctypes.c_void_p]
            ctypes.windll.user32.DestroyIcon(hicon.value)
        if rozmiar != 48:
            pow = pygame.transform.smoothscale(pow, (rozmiar, rozmiar))
        return pow
    except Exception:
        return None


def ikona_zapasowa(r):
    """Zwykła kartka, gdyby nie udało się wziąć ikony z Windows."""
    pow = pygame.Surface((r, r), pygame.SRCALPHA)
    k = r / 48
    kartka = [(10 * k, 4 * k), (30 * k, 4 * k), (38 * k, 12 * k), (38 * k, 44 * k), (10 * k, 44 * k)]
    pygame.draw.polygon(pow, (250, 250, 250), kartka)
    pygame.draw.polygon(pow, (120, 120, 120), kartka, 1)
    pygame.draw.polygon(pow, (210, 210, 210), [(30 * k, 4 * k), (30 * k, 12 * k), (38 * k, 12 * k)])
    return pow


def _rejestr(sciezka, nazwa, domyslnie):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sciezka) as k:
            return winreg.QueryValueEx(k, nazwa)[0]
    except (OSError, ImportError):
        return domyslnie


def rozmiar_ikon_pulpitu():
    return max(16, min(256, int(_rejestr(r"Software\Microsoft\Windows\Shell\Bags\1\Desktop", "IconSize", 48))))


def nazwa_na_pulpicie(sciezka):
    """Nazwa tak, jak ją pokazuje pulpit (zwykle bez rozszerzenia)."""
    nazwa = os.path.basename(sciezka)
    baza, rozszerzenie = os.path.splitext(nazwa)
    if rozszerzenie.lower() in (".lnk", ".url"):
        return baza
    ukryj = _rejestr(r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "HideFileExt", 1)
    return baza if ukryj and baza else nazwa


def zawin_podpis(tekst, font, szerokosc):
    """Najwyżej dwie linijki, jak podpis ikony na pulpicie; za długie kończy się na '...'."""
    linie, reszta = [], tekst
    while reszta and len(linie) < 2:
        n = len(reszta)
        while n > 1 and font.size(reszta[:n])[0] > szerokosc:
            n -= 1
        if n < len(reszta):
            spacja = reszta.rfind(" ", 0, n)
            if spacja > 0:
                n = spacja + 1
        linie.append(reszta[:n].strip())
        reszta = reszta[n:]
    if reszta and linie:
        ostatnia = linie[-1]
        while ostatnia and font.size(ostatnia + "...")[0] > szerokosc:
            ostatnia = ostatnia[:-1]
        linie[-1] = ostatnia + "..."
    return linie


class IkonaObraz:
    """Prawdziwa ikona pliku z podpisem (jak na pulpicie) - pająk ją bierze i zjada po kawałku."""

    def __init__(self, sciezka, x, y):
        self.karma = True
        self.ukryta = False            # dopóki pająk jej nie weźmie, widać prawdziwą ikonę pod spodem
        rozmiar = rozmiar_ikon_pulpitu()
        obraz = ikona_pliku(sciezka, rozmiar) or ikona_zapasowa(rozmiar)
        if not TRYB_OKNA:
            # na pulpicie nie ma półprzezroczystości
            obraz = obraz.copy()
            for px in range(obraz.get_width()):
                for py in range(obraz.get_height()):
                    k = obraz.get_at((px, py))
                    obraz.set_at((px, py), (k.r, k.g, k.b, 255 if k.a >= 128 else 0))
        self.obraz = obraz
        self.rozmiar = rozmiar
        ui = czcionka(["segoeui.ttf"], 12, "segoeui")
        self.lh = ui.get_linesize()
        self.podpis = []
        for linia in zawin_podpis(nazwa_na_pulpicie(sciezka), ui, 74):
            cien = ui.render(linia, False, (0, 0, 0))
            tekst = ui.render(linia, False, (255, 255, 255))
            pow = pygame.Surface((tekst.get_width() + 1, tekst.get_height() + 1), pygame.SRCALPHA)
            pow.blit(cien, (1, 1))
            pow.blit(tekst, (0, 0))
            self.podpis.append(pow)
        self.szer = max([rozmiar] + [p.get_width() for p in self.podpis])
        self.wys = rozmiar + 4 + len(self.podpis) * self.lh
        self.x, self.y = x, y
        self.zjedzone = 0.0
        # gryzy: od góry ikony (tam jest pysk) coraz głębiej
        self.gryzy = [(rozmiar * random.uniform(0.15, 0.85), rozmiar * ((k + 1) / 9 * 1.05 - 0.15),
                       rozmiar * random.uniform(0.22, 0.3)) for k in range(9)]
        self._nadgryziony = (0, obraz)

    def rect(self):
        return pygame.Rect(round(self.x - self.szer / 2), round(self.y - self.wys / 2), self.szer, self.wys)

    def rysuj(self, ekran):
        n = int(self.zjedzone * len(self.gryzy) + 0.001)
        if self._nadgryziony[0] != n:
            obraz = self.obraz.copy()
            for bx, by, r in self.gryzy[:n]:
                pygame.draw.circle(obraz, (0, 0, 0, 0), (round(bx), round(by)), round(r))
            self._nadgryziony = (n, obraz)
        r = self.rect()
        ekran.blit(self._nadgryziony[1], (r.centerx - self.rozmiar // 2, r.y))
        if self.zjedzone < 0.45:
            for i, p in enumerate(self.podpis):
                ekran.blit(p, (r.centerx - p.get_width() // 2, r.y + self.rozmiar + 4 + i * self.lh))
        return r.inflate(4, 4)


# ---------------------------------------------------------------------------
# Scena
# ---------------------------------------------------------------------------

def main():
    wejscie = Wejscie()
    muteks = None
    try:
        if not TRYB_OKNA:
            # znak dla "Feed spider", że pająk żyje
            ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
            muteks = ctypes.windll.kernel32.CreateMutexW(None, False, NAZWA_MUTEKSU)
        animacja(wejscie)
    finally:
        odblokuj_mysz()   # myszka zawsze wraca do użytkownika, nawet po błędzie albo ESC
        wejscie.stop()
        for sciezka in list(UKRYTE):
            odkryj_plik(sciezka)       # niedojedzony plik wraca na swoje miejsce
        for konsola in list(OTWARTE_KONSOLE):
            konsola.zamknij()          # pająk zamyka po sobie okna PowerShella
        if not TRYB_OKNA:
            wyrejestruj_menu()         # "Feed spider" znika z menu razem z pająkiem
        if muteks:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(muteks))


def animacja(wejscie):
    print('Box art: "Isometric Box" by Copperbadge, CC-BY 4.0 (opengameart.org)')
    print("Click the spider to make it angry. Press ESC to quit.")
    if not TRYB_OKNA:
        print('Feed it: right-click any file > "Feed spider" (Windows 11: under "Show more options").')
        print('Catch it: right-click the desktop > "Put out a spider box", click the spider until it gets tired,')
        print("then drag it into the box.")
        print('Cage: right-click the desktop > "Put out a spider cage" and drag the spider into it.')
        print("Walls: hold Ctrl+Alt and drag to draw a line; Ctrl+Alt + right click erases all lines.")
        print('Flies: right-click the desktop > "Release a fly".')
        print("Pet it: rub the cursor over the spider without clicking.")
        print("It also sneaks into a File Explorer window and minimizes itself. Find it on the taskbar.")
    wlacz_dpi()
    # okno obejmuje wszystkie monitory; MONITORY to ich prostokąty we współrzędnych okna
    mon = monitory()
    obszar = mon[0].unionall(mon[1:])
    MONITORY = [m.move(-obszar.x, -obszar.y) for m in mon]
    GLOWNY = next((m for m, z in zip(MONITORY, mon) if z.collidepoint(0, 0)), MONITORY[0])
    SZER, WYS = obszar.size
    if not TRYB_OKNA:
        PRZESUNIECIE[:] = [obszar.x, obszar.y]
        os.environ["SDL_VIDEO_WINDOW_POS"] = f"{obszar.x},{obszar.y}"
    pygame.init()

    if TRYB_OKNA:
        ekran = pygame.display.set_mode((SZER, WYS))
        tlo = TLO_OKNA
    else:
        ekran = pygame.display.set_mode((SZER, WYS), pygame.NOFRAME)
        tlo = KLUCZ
        zrob_okno_przezroczyste(obszar)
    ekran.fill(tlo)
    pygame.display.flip()
    poprzednie = []   # co było narysowane w poprzedniej klatce (do wyczyszczenia)
    if not TRYB_OKNA:
        zarejestruj_menu(zrob_ikone_menu(wczytaj_braille("pajak.txt")), zrob_ikone_kartonu())
    pygame.display.set_caption("Spider")
    zegar = pygame.time.Clock()
    napisy = Napisy(16)
    czcionka_plakietki = czcionka(["seguisb.ttf", "segoeui.ttf"], 12, "segoeui")
    wejscie.start()

    karton_zamk = wczytaj_karton("box_closed.png")
    karton_otw = wczytaj_karton("box_open.png")
    kw, kh = karton_zamk.get_size()
    karton_x, karton_y = GLOWNY.centerx, GLOWNY.centery + kh * 0.3
    linia_wnetrza = karton_y - kh * 0.12   # pająk poniżej tej linii jest jeszcze w kartonie

    KROPKI_PAJAKA[:] = [wczytaj_braille("pajak.txt")]
    pajak = Pajak(KROPKI_PAJAKA[0], karton_x, karton_y)
    sciany = pajak.sciany = Sciany(SZER, WYS)
    nakladka = None if TRYB_OKNA else pygame.display.get_wm_info().get("window")
    czcionka_litery = czcionka(["consolab.ttf", "consola.ttf"], 34, "consolas")
    start_wyjscia = linia_wnetrza + pajak.zasieg + 10
    koniec_wyjscia = linia_wnetrza - pajak.zasieg * 0.75
    pajak.postaw(karton_x, start_wyjscia)

    # Trzymanie czegoś dużego przednimi nogami (karton, okno): stopy na ściance, nogi zgięte
    przednie = {n: pajak.nogi[n].dom for n in PRZEDNIE}
    chwyt_y = min(d[1] for d in przednie.values()) * 0.6
    punkty_chwytu = {n: (d[0] * 0.9, chwyt_y) for n, d in przednie.items()}
    karton_wzgl = (0.0, chwyt_y - kw * 0.30)          # środek kartonu względem ciała
    miejsce_chwytu = (karton_x - karton_wzgl[1], karton_y)
    # Zwinięte nogi (zmęczony, niesiony)
    zwiniete = {n: (g.dom[0] * 0.42, g.dom[1] * 0.42) for n, g in pajak.nogi.items()}
    # Trzymanie czegoś małego przy pysku (kursor, plik)
    trzymanie = {n: (pajak.nogi[n].dom[0] * 0.35, pajak.pysk[1] - 30) for n in PRZEDNIE}

    s = {   # stan sceny
        "etap": "pojawia", "t": 0.0,
        "cel": None, "postoj": 0.0, "predkosc": 200.0, "czas_zycia": 0.0,
        "karton_zabrany": False, "klikniecia": 0, "cierpliwosc": random.randint(*CIERPLIWOSC),
        "odskok": None, "lot": None, "kat_trzymania": 0.0,
        "ps": None, "pisanie": None, "plik": None, "ikona": None, "ikona_wolna": None,
        "sila": 0.0, "okruchy": [], "dymek": None,
        "sesja": "plik", "mon_sesji": GLOWNY, "do_sesji": 0.0, "jedzenie": [], "gryz": 0.0,
        "lot_mon": GLOWNY,
        "run": None, "klawisze": None, "cel_klawiszy": None, "pisanie_run": None,
        "przerwany": None, "okno_chwyt": None, "x_gdzie": "plecy", "min_gdzie": "plecy", "obrona": None,
        "siec": None, "obrona_sieci": False, "nuda": 0.0, "prog_nudy": random.uniform(*NUDA),
        "do_ugryzienia": random.uniform(*CO_ILE_GRYZIE), "do_nitki": random.uniform(*CO_ILE_NITKA), "nitka": None, "jad": 0.0, "jad_kat": 0.0, "jad_reszta": [0.0, 0.0],
        "klatka": None, "klatka_chwyt": None, "zajecie": None, "zajecie_t": 0.0,
        "mysz_byla": None, "bezruch": 0.0, "po_bezruchu": False, "kat_sieci": None,
        "do_litery": random.uniform(*CO_ILE_LITERA), "zdobycz": None, "cel_litery": None,
        "wiaz": False, "wiezien": None, "z_dala": 0.0,
        "rywal": None, "rywal_ostatni": 0.0, "eks": None, "ek": {}, "eks_t": 0.0, "eks_od": 0.0,
        "muchy": [], "lup": None, "proby": 0, "skok": None, "wylinka": None, "jajo": None, "male": [],
        "do_atrakcji": random.uniform(*CO_ILE_ATRAKCJA), "worek_atrakcji": [], "siad": None, "spad": None,
        "iskry": [], "glask": [0.0, None, 0.0], "glosnik": None, "glosnik_t": 0.0, "muzyka": 0.0, "cisza": 0.0,
        "poziom": 0.0, "poziom_max": 0.05, "probka_t": 0.0, "do_tanca": 20.0, "worek": [], "pamietnik": [], "ostatni_wpis": ("", 0.0), "ogl": Ogladanie(), "liter_byly": 0, "pop": None, "pop_byl": None,
        "akt_mon": None, "akt_t": -999.0, "zegar": 0.0, "chrap": 0.0,
        "www": None, "www_p": None,
        "kradziez_t": 0.0,
        "zamyk": {"faza": "idzie", "t": 0.0},
        "karmienie": [], "kolejka_t": 0.0, "prawy_uzycia": (0.0, 0),
        "kosz": None, "kosz_rysowany": False,
        "pulapka": None, "zmeczenie": 0.0, "wytrzymalosc": random.randint(*WYTRZYMALOSC), "niesienie": None,
    }

    def monitor_przy(x, y):
        """Monitor, na którym jest punkt (albo najbliższy, jeśli punkt jest między nimi)."""
        for m in MONITORY:
            if m.collidepoint(x, y):
                return m
        return min(MONITORY, key=lambda m: math.hypot(x - max(m.left, min(m.right, x)),
                                                      y - max(m.top, min(m.bottom, y))))

    def w_monitorze(x, y, m):
        return max(m.left, min(m.right - 1, x)), max(m.top, min(m.bottom - 1, y))

    def losowy_punkt():
        m = random.choices(MONITORY, weights=[r.w * r.h for r in MONITORY])[0]
        cichy = spokojny_monitor()
        if cichy is not None and (random.random() < STRACH or monitor_przy(pajak.x, pajak.y) != cichy):
            m = cichy                     # boi się ludzi - trzyma się dalej od Ciebie
        marg = pajak.zasieg * 0.8
        return (random.uniform(m.left + marg, m.right - marg), random.uniform(m.top + marg, m.bottom - marg))

    def zacznij_karmienie():
        zad = s["karmienie"].pop(0)
        sciezka = os.path.normpath(os.path.abspath(zad["path"]))
        powod = czy_mozna_zjesc(sciezka)
        if powod:
            print(f"The spider won't eat {sciezka}: {powod}")
            dymek(random.choice(["???", "?!?!", "0_0"]), 1.2)
            return
        try:
            ikona = IkonaObraz(sciezka, zad["x"], zad["y"])
        except Exception as blad:          # nigdy nie wywracamy pająka przez jeden plik
            print(f"The spider couldn't pick up {sciezka}: {blad}")
            dymek("???", 1.2)
            return
        ikona.ukryta = True
        s["ikona"] = ikona
        s["plik"] = {"nazwa": os.path.basename(sciezka), "sciezka": sciezka, "rodzaj": "karma"}
        dymek(random.choice(["!!", "0101!", "!!!!"]), 0.8)
        etap("bierze")

    def nowe_okno_ps(m):
        if PRAWDZIWY_POWERSHELL and not TRYB_OKNA:
            return PrawdziwyPowerShell(katalog_domowy(), m)
        return OknoPowerShell(katalog_domowy(), m)

    def noga_do(kx):
        """Którą przednią nogą sięgnąć do klawisza (tą od jego strony)."""
        lewa, prawa = (pajak.na_ekran(pajak.nogi[n].dom)[0] for n in PRZEDNIE)
        return PRZEDNIE[0] if abs(kx - lewa) <= abs(kx - prawa) else PRZEDNIE[1]

    def miejsce_do_pisania(p, kx, ky, dt):
        """Pająk stoi pod tekstem i sięga przednimi nogami do klawiszy. Kiedy kursor ucieknie
        za daleko, przestaje pisać, odwraca się, idzie w nowe miejsce i odwraca z powrotem.
        True = stoi i może pisać."""
        cel_y = ky + 200
        kot = p.get("kotwica")
        if (kot is None or abs(kx - kot[0]) > 130 or abs(cel_y - kot[1]) > 40
                or (not p.get("przestawia") and math.hypot(pajak.x - kot[0], pajak.y - kot[1]) > 40)):
            kot = p["kotwica"] = (kx + 100, cel_y)
            p["przestawia"], p["doszedl"] = True, False
            p["obracaj"] = math.hypot(kot[0] - pajak.x, kot[1] - pajak.y) > 120
            pajak.chwyt = {}
        if p.get("przestawia"):
            if not p["doszedl"] and pajak.idz_do(*kot, 330, dt, obracaj=p["obracaj"]):
                p["doszedl"] = True
            if p["doszedl"]:
                pajak.kat_cel = 0.0
                if abs(roznica_katow(pajak.kat, 0.0)) < 6:
                    p["przestawia"] = False
            return False
        pajak.kat_cel = 0.0
        return True

    def postaw_pulapke(zad):
        """Karton z menu "Put out a spider box" - tam, gdzie kliknąłeś prawym na pulpicie."""
        if s["etap"] in ("do_kartonu", "pulapka_zamyka", "karton_czeka", "karton_niesiony", "do_kosza",
                         "ucieczka", "niesie_do_kosza", "wrzuca_do_kosza"):
            return
        prawy = wejscie.prawy
        if prawy and time.time() - prawy[2] < 60:
            x, y = prawy[0], prawy[1]
        else:
            x, y = zad.get("x", 0) - PRZESUNIECIE[0], zad.get("y", 0) - PRZESUNIECIE[1]
        m = monitor_przy(x, y)
        x = max(m.left + kw / 2, min(m.right - kw / 2, x))
        y = max(m.top + kh / 2, min(m.bottom - kh / 2, y))
        s["pulapka"] = {"x": x, "y": y, "linia": y - kh * 0.12, "t": 0.0, "przes": (0.0, 0.0),
                        "zamkniety": False, "napis": None, "napis_t": 0.0}
        if s["etap"] == "zycie":
            pajak.patrz_na(x, y)
            dymek(random.choice(["?!", "0_0", "!?!?"]), 0.9)

    def rect_kartonu():
        pul = s["pulapka"]
        return pygame.Rect(round(pul["x"] - kw * 0.42), round(pul["y"] - kh * 0.45), round(kw * 0.84), round(kh * 0.9))

    def znajdz_kosz():
        """Ikona Kosza na pulpicie; jeśli jej nie ma (albo test w oknie), rysujemy własny kosz."""
        k = None if TRYB_OKNA else polozenie_kosza()
        if k:
            s["kosz"] = pygame.Rect(k[0] - PRZESUNIECIE[0], k[1] - PRZESUNIECIE[1], k[2], k[3])
            s["kosz_rysowany"] = False
        else:
            s["kosz"] = pygame.Rect(GLOWNY.left + 20, GLOWNY.bottom - 150, 80, 90)
            s["kosz_rysowany"] = True

    def nad_koszem():
        return s.get("kosz") is not None and s["kosz"].inflate(30, 30).collidepoint(pozycja_myszy())

    def postaw_klatke(zad):
        """Klatka z menu "Put out a spider cage"; drugi raz - pusta klatka znika."""
        if s["klatka"]:
            if s["etap"] not in ("w_klatce", "w_rece"):
                s["klatka"] = None
            return
        prawy = wejscie.prawy
        if prawy and time.time() - prawy[2] < 60:
            x, y = prawy[0], prawy[1]
        else:
            x, y = zad.get("x", 0) - PRZESUNIECIE[0], zad.get("y", 0) - PRZESUNIECIE[1]
        m = monitor_przy(x, y)
        s["klatka"] = Klatka(max(m.left + 170, min(m.right - 170, x)), max(m.top + 160, min(m.bottom - 190, y)))
        if s["etap"] == "zycie":
            pajak.patrz_na(x, y)
            dymek(random.choice(["?!", "0_0", "!?!?"]), 0.9)

    def spokojny_monitor():
        """Monitor, na którym akurat nic nie robisz (albo None, gdy to bez znaczenia)."""
        if len(MONITORY) < 2:
            return None
        zajety = s["akt_mon"] if s["zegar"] - s["akt_t"] < 60 else None
        if s["ogl"].oglada(MONITORY):
            zajety = monitor_przy(*s["ogl"].prost.center)
        if zajety is None:
            return None
        return max((m for m in MONITORY if m != zajety),
                   key=lambda m: math.dist(m.center, zajety.center), default=None)

    def zasnij():
        pajak.chwyc(zwiniete)
        dymek("zzz", 1.2)
        etap("zmeczony")

    def zamknij_okno():
        s["zamyk"] = {"faza": "idzie", "t": 0.0}
        etap("zamyka_okno")

    def wznow():
        """Wraca do tego, co robił przed kradzieżą X."""
        pajak.chwyt = {}
        if s["ps"] is None:                    # okna już nie ma
            s["ikona"] = None if s["przerwany"][0] == "bierze" else s["ikona"]
            etap("zycie")
            s["cel"], s["postoj"] = None, 0.6
            return
        s["etap"], s["t"] = s["przerwany"]
        if s["etap"] in ("odnosi", "je"):
            pajak.chwyc(trzymanie)             # znowu łapie swoje jedzenie

    def bronic_przyciskow(e, t):
        """Czy teraz można rzucić się do obrony okna (nie w trakcie innej ważnej sceny)."""
        ps = s["ps"]
        return bool(ps and not ps.bez_x and ps.zamykanie is None and ps.pojawianie is None
                    and getattr(ps, "gotowy", True) and s["obrona"] is None
                    and (e in ("podchodzi", "pisze", "je_tekst", "kradnie_min", "zycie", "bierze", "odnosi", "je")
                         or (e == "zamyka_okno" and s["zamyk"]["faza"] == "idzie")))

    def przynies_okno(m):
        """Pająk wraca zza prawej krawędzi, ciągnąc okno PowerShella na monitor m."""
        ps = nowe_okno_ps(m)
        s["ps"], s["mon_sesji"] = ps, m
        pajak.chwyt = {}
        pajak.kat = pajak.kat_cel = -90.0
        pajak.postaw(SZER + pajak.zasieg + 40, m.top + max(pajak.zasieg * 0.6, m.h * 0.1 + ps.wys / 2))
        pajak.chwyc(punkty_chwytu, natychmiast=True)
        ps.y = pajak.y - ps.wys / 2
        etap("przynosi")

    def etap(nowy):
        s["etap"], s["t"] = nowy, 0.0
        wpis = WPISY_PAMIETNIKA.get(nowy)
        if wpis and (wpis != s["ostatni_wpis"][0] or time.time() - s["ostatni_wpis"][1] > 90):
            s["pamietnik"].append(time.strftime("%H:%M ") + wpis)
            s["ostatni_wpis"] = (wpis, time.time())
        if DZIENNIK_ETAPOW is not None:
            DZIENNIK_ETAPOW.append(nowy)

    def dymek(tekst, czas, kolor=KOLOR_ZNAKOW):
        s["dymek"] = [tekst, czas, kolor]

    def wkurz_sie():
        etap("zlosc")
        dymek(random.choice(ODGLOSY_ZLOSC), 1.0, KOLOR_ZLY)

    while True:
        dt = min(zegar.tick(FPS) / 1000.0, 0.05)
        s["t"] += dt

        zdarzenia_pg = pygame.event.get()
        for zd in zdarzenia_pg:
            if zd.type == pygame.QUIT or (zd.type == pygame.KEYDOWN and zd.key == pygame.K_ESCAPE):
                pygame.quit()
                return
        if wcisniety_esc():
            pygame.quit()
            return
        klik = wejscie.zdarzenia(zdarzenia_pg)

        # gdzie teraz coś robisz i czy coś oglądasz
        s["zegar"] += dt
        litery = wejscie.ile_liter - s["liter_byly"]
        s["liter_byly"] = wejscie.ile_liter
        s["ogl"].aktualizuj(dt, litery)
        if litery and s["ogl"].klucz and s["ogl"].prost:
            s["akt_mon"], s["akt_t"] = monitor_przy(*s["ogl"].prost.center), s["zegar"]
        ogladasz = s["ogl"].oglada(MONITORY)

        # ściany rysowane przez Ciebie
        rysunek, wejscie.rysunek = wejscie.rysunek, []
        for rodzaj, x_, y_ in rysunek:
            if rodzaj == "start":
                sciany.zacznij(x_, y_)
            elif rodzaj == "punkt":
                sciany.dodaj(x_, y_)
            else:
                sciany.wyczysc()

        # okna pająka na wierzchu (nad Twoimi programami)
        s["z_dala"] -= dt
        if s["z_dala"] <= 0:
            s["z_dala"] = 0.2
            okna_na_wierzch(nakladka)

        # pliki z menu "Feed spider"
        s["kolejka_t"] -= dt
        if s["kolejka_t"] <= 0:
            s["kolejka_t"] = 0.4
            for zad in odbierz_karmienie():
                if zad.get("typ") == "cage":
                    postaw_klatke(zad)
                    continue
                if zad.get("typ") == "box":
                    postaw_pulapke(zad)
                    continue
                if zad.get("typ") == "fly":
                    prawy = wejscie.prawy
                    x, y = prawy[:2] if prawy and time.time() - prawy[2] < 60 else (
                        zad.get("x", 0) - PRZESUNIECIE[0], zad.get("y", 0) - PRZESUNIECIE[1])
                    if len(s["muchy"]) < 6:
                        s["muchy"].append(Mucha(monitor_przy(x, y), x, y))
                    continue
                prawy = wejscie.prawy
                if prawy and time.time() - prawy[2] < 60:
                    # leży tam, gdzie kliknąłeś prawym; kilka plików naraz - jeden pod drugim
                    t0, ile = s["prawy_uzycia"]
                    ile = ile + 1 if t0 == prawy[2] else 0
                    s["prawy_uzycia"] = (prawy[2], ile)
                    x, y = prawy[0], prawy[1] + 75 * ile
                else:
                    x, y = zad.get("x", 0) - PRZESUNIECIE[0], zad.get("y", 0) - PRZESUNIECIE[1]
                s["karmienie"].append({"path": zad["path"], "x": x, "y": y})
        e, t = s["etap"], s["t"]

        karton_obraz = karton_otw if not s["karton_zabrany"] else None
        przes_kartonu = (0.0, 0.0)
        skala_kartonu = 1.0
        karton_trzymany = e in ("chwyta", "ciagnie")
        bujanie_kartonu = 0.0
        pajak_widoczny = e not in ("pojawia", "trzesie", "otwiera", "pulapka_zamyka", "karton_czeka",
                                   "karton_niesiony", "do_kosza") and not (e == "ucieczka" and t < 1.2)
        zly = e in ("zlosc", "goni", "trzyma", "rzuca", "poluje", "gryzie")
        if e == "rywal" and s["rywal"] and s["rywal"]["f"] in ("zaczepia", "klotnia", "wpycha", "zamyka"):
            zly = True
        strefy = []

        run = s["run"]
        if run is not None and getattr(run, "prawdziwy", False):
            if run.blad:
                run.zamknij()
                zast = OknoUruchom()
                zast.x, zast.y, zast.tekst = run.x, run.y, run.tekst
                s["run"] = zast
            elif run.zniknal:
                run.zamknij()
                s["run"], s["klawisze"] = None, None
                pajak.chwyt = {}
                dymek(random.choice(["?!?!", "!!!!", "0_0"]), 0.9)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6
                e, t = s["etap"], s["t"]

        ps = s["ps"]
        if ps is not None and getattr(ps, "prawdziwy", False):
            if ps.zniknal:
                # zamknąłeś mu okno!
                s["ps"] = ps = None
                if e in ("przynosi", "podchodzi", "pisze", "je_tekst", "kradnie_x", "kradnie_min"):
                    pajak.chwyt = {}
                    dymek(random.choice(["?!?!", "!!!!", "0_0"]), 0.9)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.6
                    e, t = s["etap"], s["t"]
            elif ps.blad and ps.zamykanie is None:
                print("Couldn't open a real PowerShell window - the spider draws one instead.")
                zast = OknoPowerShell(katalog_domowy(), s["mon_sesji"])
                zast.x, zast.y = ps.x, ps.y
                ps.zamknij()
                s["ps"] = ps = zast
            elif ps.przesuniety:
                # przesunąłeś prawdziwe okno - pająk biegnie wyrwać z niego X
                ps.przesuniety = False
                moze_ukrasc = e in ("podchodzi", "pisze", "je_tekst") or (
                    e == "zamyka_okno" and s["zamyk"]["faza"] == "idzie")
                if moze_ukrasc and not ps.bez_x:
                    s["przerwany"] = (e, t)
                    pajak.chwyt = {}
                    dymek("!!!!", 0.6, KOLOR_ZLY)
                    etap("kradnie_x")
            if ps is not None and getattr(ps, "prawdziwy", False) and ps.bez_x:
                strefy.append(lambda x, y, ps=ps: ps.rect_x().collidepoint(x, y))   # nie ma czego kliknąć
            if ps is not None and getattr(ps, "prawdziwy", False) and ps.bez_min:
                strefy.append(lambda x, y, ps=ps: ps.rect_min().collidepoint(x, y))
            if ps is not None and getattr(ps, "prawdziwy", False) and ps.bez_max:
                strefy.append(lambda x, y, ps=ps: ps.rect_max().collidepoint(x, y))

        # od kiedy myszka stoi w miejscu
        mysz = tuple(pozycja_myszy())
        if s["mysz_byla"] is None or math.dist(mysz, s["mysz_byla"]) > 3:
            if s["jad"] <= 0:
                s["bezruch"], s["po_bezruchu"] = 0.0, False
            s["mysz_byla"] = mysz
            if s["jad"] <= 0 and not s["wiezien"] and s["lot"] is None and s["etap"] not in ("trzyma", "wlecze", "wiaze"):
                s["akt_mon"], s["akt_t"] = monitor_przy(*mysz), s["zegar"]
        else:
            s["bezruch"] += dt

        # muzyka: tylko poziom głośności, żadnego nagrywania
        s["probka_t"] -= dt
        s["do_tanca"] -= dt
        if s["probka_t"] <= 0:
            s["probka_t"] = 0.06 if e == "tanczy" else 0.25
            s["glosnik_t"] -= s["probka_t"]
            if s["glosnik"] is None or s["glosnik_t"] <= 0 and e != "tanczy":
                if s["glosnik"]:
                    s["glosnik"].zwolnij()
                s["glosnik"], s["glosnik_t"] = Dzwiek(), 60.0      # co minutę od nowa (mogłeś zmienić słuchawki)
            s["poziom"] = s["glosnik"].poziom()
            s["poziom_max"] = max(0.03, s["poziom"], s["poziom_max"] * 0.995)
            if s["poziom"] > 0.01:
                s["muzyka"], s["cisza"] = s["muzyka"] + s["probka_t"], 0.0
            else:
                s["cisza"] += s["probka_t"]
                if s["cisza"] > 1.5:
                    s["muzyka"] = 0.0

        # głaskanie: kursor jeździ po pająku w tę i z powrotem, bez klikania
        gl = s["glask"]
        gl[0] *= math.exp(-1.1 * dt)
        if gl[1] is not None and pajak.trafiony(*mysz) and not wejscie.trzymany:
            gl[0] += min(60.0, math.dist(mysz, gl[1]))
        gl[1] = mysz
        if e == "zycie" and gl[0] > 240 and not s["klatka"] and not s["pulapka"] and s["jad"] <= 0:
            pajak.chwyt, s["odskok"] = {}, None
            etap("glaskany")
            e, t = s["etap"], s["t"]

        # muchy (pacnięta kliknięciem = pająk zły)
        for mu in list(s["muchy"]):
            mu.aktualizuj(dt, mysz)
            strefy.append(mu.trafiona)
            if any(r_ == "down" and mu.trafiona(x_, y_) for r_, x_, y_ in klik):
                s["muchy"].remove(mu)
                klik = []
                for _ in range(9):
                    s["okruchy"].append([mu.x, mu.y, random.uniform(-170, 170), random.uniform(-200, 40), 0.0,
                                         random.choice("x*.,")])
                if e in ("zycie", "mucha_skrada", "mucha_skok"):
                    pajak.chwyt = {}
                    wkurz_sie()
                    dymek("MY FLY!!1", 1.3, KOLOR_ZLY)
                    e, t = s["etap"], s["t"]
            elif mu.tryb == "odlatuje" and mu.poza():
                s["muchy"].remove(mu)
            elif mu.zycie > 120 and mu.tryb in ("lata", "siedzi"):
                mu.tryb = "odlatuje"

        # wylinka rozsypuje się ze starości albo od dotknięcia
        wy = s["wylinka"]
        if wy:
            wy.t += dt
            if wy.t > 28 or wy.t > 2 and wy.dotknieta(*mysz):
                s["wylinka"] = None
                for _ in range(34):
                    kat_, r_ = random.uniform(0, 6.28), random.uniform(10, 150)
                    s["okruchy"].append([wy.srodek[0] + math.cos(kat_) * r_, wy.srodek[1] + math.sin(kat_) * r_,
                                         random.uniform(-60, 60), random.uniform(-90, 40), random.uniform(0, 0.3),
                                         random.choice(".,'`:")])

        # kokon: pęka po czasie (albo gdy go klikniesz - ale wtedy mama jest zła)
        j = s["jajo"]
        if j and e != "jajo_sklada":
            j["t"] += dt
            strefy.append(lambda x, y, j=j: math.dist((x, y), (j["x"], j["y"])) < 34)
            tracony = any(r_ == "down" and math.dist((x_, y_), (j["x"], j["y"])) < 34 for r_, x_, y_ in klik)
            if tracony and e in ("zycie", "za_toba"):
                klik = []
                wkurz_sie()
                dymek("MY EGGS!!1", 1.3, KOLOR_ZLY)
                e, t = s["etap"], s["t"]
            if tracony or j["t"] > j["czas"]:
                s["jajo"] = None
                for i in range(ILE_MALYCH):
                    ma = Pajak(KROPKI_PAJAKA[0], j["x"], j["y"])
                    ma.ustaw_skale(random.uniform(0.15, 0.2))
                    kat_ = i * 2 * math.pi / ILE_MALYCH + random.uniform(-0.3, 0.3)
                    s["male"].append({"p": ma, "t": -random.uniform(0, 0.6), "c": (
                        j["x"] + math.cos(kat_) * random.uniform(110, 240), j["y"] + math.sin(kat_) * random.uniform(110, 240)),
                        "v": random.uniform(210, 320), "kat": kat_, "f": "wychodzi", "zycie": random.uniform(20, 27)})
                for _ in range(16):
                    s["okruchy"].append([j["x"], j["y"], random.uniform(-160, 160), random.uniform(-240, 20), 0.0,
                                         random.choice("~-'*")])
                if not tracony:
                    dymek("babies!!1", 1.6)

        # małe pająki: rozbiegają się, chodzą za mamą, uciekają przed myszką, a potem idą w świat
        for ma in list(s["male"]):
            mp = ma["p"]
            ma["t"] += dt
            if ma["t"] < 0:
                continue
            ucieka = math.dist(mysz, (mp.x, mp.y)) < 115 and ma["f"] != "odchodzi"
            if ucieka:
                kat_ = math.atan2(mp.y - mysz[1], mp.x - mysz[0]) + random.uniform(-0.4, 0.4)
                ma["c"] = w_monitorze(mp.x + math.cos(kat_) * 190, mp.y + math.sin(kat_) * 190, monitor_przy(mp.x, mp.y))
                ma["paniki"] = 0.5
            ma["paniki"] = ma.get("paniki", 0.0) - dt
            szybko = ma["v"] * (2.0 if ma["paniki"] > 0 else 1.0)
            if mp.idz_do(*ma["c"], szybko, dt):
                if ma["f"] == "odchodzi":
                    s["male"].remove(ma)
                    continue
                ma["f"] = "za_mama"
                kat_ = random.uniform(0, 6.28)
                blisko = random.uniform(95, 210)
                ma["c"] = (pajak.x + math.cos(kat_) * blisko, pajak.y + math.sin(kat_) * blisko)
                ma["v"] = random.uniform(190, 330)
            if ma["t"] > ma["zycie"] and ma["f"] != "odchodzi":
                ma["f"], ma["v"] = "odchodzi", random.uniform(240, 340)
                ma["c"] = min(((-60, mp.y), (SZER + 60, mp.y), (mp.x, -60), (mp.x, WYS + 60)),
                              key=lambda q: math.dist(q, (mp.x, mp.y)))
                if e == "zycie" and not s["dymek"]:
                    dymek("bye!! write me", 1.4)
            mp.aktualizuj(dt)

        for o in s["iskry"]:
            o[0] += o[2] * dt
            o[1] += o[3] * dt
            o[4] += dt
        s["iskry"] = [o for o in s["iskry"] if o[4] < o[7]]

        www = s["www"]
        if www and (www.zniknal or www.blad):
            if www.blad:
                print("The spider couldn't open its browser.")
            www.zamknij()
            s["www"], pajak.chwyt = None, {}
            if e.startswith("www"):
                dymek(random.choice(["?!?!", "!!!!", "0_0"]), 0.9)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6
                e, t = s["etap"], s["t"]

        # Jest klatka? Pająka można po prostu wziąć do ręki i do niej wsadzić.
        if s["klatka"] and not s["pulapka"] and e in ("zycie", "zmeczony"):
            for rodzaj, mx, my in klik:
                if rodzaj == "down" and pajak.trafiony(mx, my):
                    s["niesienie"] = (pajak.x - mx, pajak.y - my)
                    s["odskok"], pajak.chwyt = None, {}
                    dymek("!?", 0.6)
                    etap("w_rece")
                    e, t = s["etap"], s["t"]
                    klik = []
                    break

        # Pajęczyna: złap i pociągnij. Pająk jej broni.
        siec = s["siec"]
        if siec and e not in ("do_kartonu", "pulapka_zamyka", "w_rece", "w_klatce"):
            strefy.append(lambda x, y, siec=siec: siec.trafiona(x, y) and not pajak.trafiony(x, y))
            for rodzaj, mx, my in klik:
                if rodzaj == "down" and siec.trafiona(mx, my) and not pajak.trafiony(mx, my):
                    siec.chwyt, siec.pociag = (mx, my), (0.0, 0.0)
                    if e in ("zycie", "tka", "idzie_tkac", "spi"):
                        s["obrona_sieci"] = True
                        s["odskok"], pajak.chwyt = None, {}
                        dymek(random.choice(["!!!!", "11!!", "MY WEB!!1"]), 0.9, KOLOR_ZLY)
                        etap("goni")
                        e, t = s["etap"], s["t"]
            if siec.chwyt:
                if not wejscie.trzymany or e in ("trzyma", "rzuca"):
                    siec.chwyt, siec.pociag = None, (0.0, 0.0)
                else:
                    mx, my = pozycja_myszy()
                    siec.pociag = (mx - siec.chwyt[0], my - siec.chwyt[1])
                    if math.hypot(*siec.pociag) > Siec.PROG:
                        for sx, sy in siec.rozerwij(*siec.chwyt)[::3]:
                            s["okruchy"].append([sx, sy, random.uniform(-70, 70), random.uniform(-110, 10), 0.0,
                                                 random.choice("/\\-|~")])
                        if siec.rwania >= siec.potrzeba or len(siec.nici) < siec.wszystkich * 0.3:
                            s["siec"] = None           # zerwana do końca
                            s["nuda"], s["prog_nudy"] = 0.0, random.uniform(*NUDA)
                            dymek("?!?!", 1.2)

        # Myszka przywiązana w kącie: szybkie potrząsanie zrywa pajęczynę
        w_ = s["wiezien"]
        if w_:
            mx, my = pozycja_myszy()
            dx_, dy_ = mx - w_["x"], my - w_["y"]
            d_ = math.hypot(dx_, dy_)
            w_["t"] += dt
            w_["energia"] *= math.exp(-1.6 * dt)
            if d_ > 3:
                w_["energia"] += min(d_, 220)
                if d_ > 15:
                    if dx_ * w_["kier"][0] + dy_ * w_["kier"][1] < 0:
                        w_["zwroty"].append(w_["t"])
                    w_["kier"] = (dx_, dy_)
            w_["zwroty"] = [z_ for z_ in w_["zwroty"] if w_["t"] - z_ < 1.5]
            zerwana = len(w_["zwroty"]) >= 6 and w_["energia"] > 500
            if zerwana or w_["t"] > CZAS_NA_UWIEZI or e in ("w_rece", "w_klatce", "do_kartonu"):
                s["wiezien"] = None
                for _ in range(26):
                    s["okruchy"].append([w_["x"] + random.uniform(-40, 40), w_["y"] + random.uniform(-40, 40),
                                         random.uniform(-220, 220), random.uniform(-260, 60), 0.0,
                                         random.choice("/\\-|~")])
                if zerwana:
                    dymek(random.choice(["?!?!", "!!??", "NO!!1"]), 1.0, KOLOR_ZLY)
            else:
                ustaw_mysz(w_["x"], w_["y"])
                strefy.append(lambda x, y: True)       # związaną myszką niczego nie klikniesz
                klik = []

        # Po ugryzieniu myszka sama schodzi na bok
        if s["jad"] > 0:
            s["jad"] -= dt
            if s["lot"] is None and not s["wiezien"]:
                faza = s["jad"] * 9
                reszta = s["jad_reszta"]
                reszta[0] += (math.cos(s["jad_kat"]) * 170 + math.sin(faza) * 90) * dt
                reszta[1] += (math.sin(s["jad_kat"]) * 170 + math.cos(faza * 1.3) * 90) * dt
                dx_, dy_ = int(reszta[0]), int(reszta[1])
                if dx_ or dy_:
                    reszta[0] -= dx_
                    reszta[1] -= dy_
                    przesun_mysz(dx_, dy_)

        # Eksplorator: wypędzasz go kliknięciem, zamknięciem / przywróceniem okna albo potrząsaniem
        ex = s["eks"]
        if ex is not None and e.startswith("eks_") and e != "eks_wygnany":
            ek = s["ek"]
            powod = None
            widac = e != "eks_w_pasku" or ek.get("h", 0) > 0.3
            if widac:
                strefy.append(pajak.trafiony)
            if widac and any(r_ == "down" and pajak.trafiony(x_, y_) for r_, x_, y_ in klik):
                powod = "klik"
            elif ex.zniknal:
                powod = "zamkniete"
            elif e not in ("eks_czeka", "eks_min", "eks_wraca"):
                zwiniete = ex.zminimalizowane()
                if ex.zwiniete and not zwiniete and t > 0.8:
                    powod = "przywrocone"
                elif zwiniete and not ex.zwiniete:
                    powod = "schowane"
                elif e in ("eks_lazi", "eks_siega"):
                    if ek.get("jazda") is None:
                        ek["jazda"] = Jazda(ex.prost.topleft)
                    dx_, dy_, strzasniety = ek["jazda"].ruch(ex.prost.topleft, dt)
                    if dx_ or dy_:
                        pajak.przesun(dx_, dy_)            # jedzie razem z oknem
                        ek["c"] = None
                        if not s["dymek"]:
                            dymek("WHOA!!1", 0.6)
                    kl = wejscie.ostatni_klik
                    if strzasniety:
                        powod = "strzasniety"
                    elif (kl and kl[2] > s["eks_od"] and ex.prost.collidepoint(kl[:2])
                          and kl[1] > ex.prost.top + 48):
                        powod = "klik_okna"
            if powod:
                if powod == "zamkniete":
                    s["eks"] = None
                if powod == "przywrocone":
                    pajak.postaw(*ex.prost.center)
                # okno, którego dotknąłeś, zostaje Tobie; inaczej pająk zabiera je ze sobą
                ek["zostaw"] = powod in ("przywrocone", "schowane", "klik_okna", "strzasniety")
                ex.trzes(0)
                pajak.chwyt = {}
                if powod == "strzasniety":
                    ex.zwolnij()
                    s["eks"] = None
                    s["spad"] = {"vx": random.uniform(-260, 260), "vy": -420.0, "t": 0.0}
                    dymek("AAAA!!1", 1.2, KOLOR_ZLY)
                    etap("spada")
                else:
                    etap("eks_wygnany")
                e, t = s["etap"], s["t"]
                klik = []

        # Próbujesz zamknąć okno? Pająk pędzi, łapie myszkę, rzuca nią i zabiera X i powiększanie.
        if not s["wiezien"] and bronic_przyciskow(e, t):
            strefy.append(lambda x, y, ps=ps: ps.rect_x().collidepoint(x, y) or ps.rect_max().collidepoint(x, y))
            klikniety = any(r_ == "down" and (ps.rect_x().collidepoint(x_, y_) or ps.rect_max().collidepoint(x_, y_))
                            for r_, x_, y_ in klik)
            if klikniety or math.dist(pozycja_myszy(), ps.przycisk_x()) < 140:
                s["obrona"] = (e, t)
                s["wiaz"] = random.random() < SZANSA_WIAZANIA
                pajak.chwyt = {}
                dymek(random.choice(["!!!!", "11!!", "NO!!1"]), 0.8, KOLOR_ZLY)
                etap("goni")
                e, t = s["etap"], s["t"]
                klik = []

        # Okno PowerShella można złapać myszką i przesunąć. Pająkowi się to nie podoba:
        # biegnie do okna i wyrywa z niego X.
        if (ps and not getattr(ps, "prawdziwy", False) and ps.zamykanie is None and ps.pojawianie is None
                and e != "przynosi"):
            strefy.append(lambda x, y, ps=ps: ps.rect().collidepoint(x, y))
            for rodzaj, mx, my in klik:
                if rodzaj != "down" or not ps.rect().collidepoint(mx, my):
                    continue
                if s["ikona"] and s["ikona"].rect().inflate(16, 16).collidepoint(mx, my):
                    continue                   # to ikona pliku, nie okno
                s["okno_chwyt"] = (mx - ps.x, my - ps.y)
                moze_ukrasc = e in ("podchodzi", "pisze", "je_tekst") or (
                    e == "zamyka_okno" and s["zamyk"]["faza"] == "idzie")
                if moze_ukrasc and not ps.bez_x:
                    s["przerwany"] = (e, t)
                    pajak.chwyt = {}
                    dymek("!!!!", 0.6, KOLOR_ZLY)
                    etap("kradnie_x")
                else:
                    dymek(random.choice(ODGLOSY_KLIKNIECIE), 0.6)
        if s["okno_chwyt"]:
            if ps and ps.zamykanie is None and wejscie.trzymany:
                mx, my = pozycja_myszy()
                ps.x, ps.y = mx - s["okno_chwyt"][0], my - s["okno_chwyt"][1]
            else:
                s["okno_chwyt"] = None

        # =============== wstęp: karton ===============
        if e == "pojawia":
            karton_obraz = karton_zamk
            skala_kartonu = wygladzenie(t / 0.6) * (1 + 0.15 * math.sin(min(t, 0.6) / 0.6 * math.pi))
            if t > 0.9:
                etap("trzesie")

        elif e == "trzesie":
            karton_obraz = karton_zamk
            sila = 2 + t * 5
            przes_kartonu = (random.uniform(-sila, sila), random.uniform(-sila / 2, sila / 2))
            if t > 1.4:
                etap("otwiera")

        elif e == "otwiera":
            skala_kartonu = 1 + 0.08 * math.sin(min(t / 0.3, 1) * math.pi)
            if t > 0.7:
                etap("wychodzi")

        elif e == "wychodzi":
            pajak.y = start_wyjscia + (koniec_wyjscia - start_wyjscia) * wygladzenie(t / 2.4)
            if t > 2.6:
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.4

        # =============== życie na pulpicie ===============
        elif e == "zycie":
            if pajak.skala != 1.0:
                pajak.ustaw_skale(1.0, plynnie=True)
            s["czas_zycia"] += dt
            s["zmeczenie"] = max(0.0, s["zmeczenie"] - dt * 0.02)   # powoli odpoczywa
            strefy.append(pajak.trafiony)
            for rodzaj, mx, my in klik:
                if rodzaj == "down" and pajak.trafiony(mx, my):
                    # kliknięty - podskakuje i odwraca się do kursora
                    if s["pulapka"]:
                        # na pulpicie stoi karton: klikanie go męczy (zamiast złościć)
                        s["zmeczenie"] = min(1.0, s["zmeczenie"] + 1 / s["wytrzymalosc"])
                    else:
                        s["klikniecia"] += 1
                    dx, dy = pajak.x - mx, pajak.y - my
                    d = math.hypot(dx, dy) or 1
                    sila = 600 * (1 - 0.5 * s["zmeczenie"])
                    s["odskok"] = [dx / d * sila, dy / d * sila, 0.18]
                    pajak.patrz_na(mx, my)
                    dymek(random.choice(ODGLOSY_ZMECZENIE if s["pulapka"] else ODGLOSY_KLIKNIECIE), 0.7)
                    s["cel"], s["postoj"] = None, 0.6
            if s["odskok"]:
                vx, vy, zostalo = s["odskok"]
                skok = w_monitorze(pajak.x + vx * dt, pajak.y + vy * dt, monitor_przy(pajak.x, pajak.y))
                if not sciany.przecina((pajak.x, pajak.y), skok):
                    pajak.x, pajak.y = skok
                s["odskok"][2] -= dt
                if s["odskok"][2] <= 0:
                    s["odskok"] = None
            elif s["pulapka"] and s["zmeczenie"] >= 0.95:
                zasnij()                       # padł - teraz można go wziąć i wrzucić do kartonu
            elif s["klikniecia"] >= s["cierpliwosc"]:
                wkurz_sie()
            elif s["postoj"] > 0:
                s["postoj"] -= dt
                if s["zajecie"] == "patrzy":           # przygląda się Twojej myszce
                    pajak.patrz_na(*pozycja_myszy())
                elif s["zajecie"] == "czysci":         # czyści sobie nogi o pysk
                    s["zajecie_t"] -= dt
                    if s["zajecie_t"] <= 0:
                        s["zajecie_t"] = random.uniform(0.22, 0.4)
                        gx_, gy_ = pajak.na_ekran(pajak.pysk)
                        pajak.stuknij(random.choice(PRZEDNIE), gx_ + random.uniform(-8, 8), gy_, powrot=0.1)
            else:
                s["zajecie"] = None
                if s["cel"] is None:
                    s["cel"] = losowy_punkt()
                    s["predkosc"] = random.uniform(*PREDKOSC_SPACERU)
                doszedl = pajak.idz_do(*s["cel"], s["predkosc"] * (1 - 0.6 * s["zmeczenie"]), dt)
                if pajak.zablokowany:              # za ścianą - wymyśla inny cel
                    s["cel"], s["postoj"] = None, 0.4
                    if random.random() < 0.15:
                        dymek("?!", 0.7)
                elif doszedl:
                    s["cel"] = None
                    # czasem odpoczywa dłużej, jak prawdziwy pająk
                    s["postoj"] = random.uniform(2, 5) if random.random() < 0.25 else random.uniform(0.15, 0.6)
                    cichy = spokojny_monitor()
                    if cichy is not None and monitor_przy(pajak.x, pajak.y) != cichy:
                        s["postoj"] = 0.2          # przy człowieku nie odpoczywa
                    if s["postoj"] > 1.5:
                        s["zajecie"], s["zajecie_t"] = random.choice(["patrzy", "czysci", None]), 0.4
            wolny = s["karton_zabrany"] and not s["pulapka"] and not s["klatka"] and not s["wiezien"]
            s["do_litery"] -= dt
            spi_myszka = s["bezruch"] >= BEZRUCH and not ogladasz     # nie ma Cię przy komputerze
            if ogladasz:
                s["do_ugryzienia"] = max(s["do_ugryzienia"], 20.0)     # nie przeszkadza w seansie
                s["nuda"] = 0.0
                s["do_litery"] = max(s["do_litery"], 10.0)
            if wolny and s["etap"] == "zycie":
                s["nuda"] += dt
                s["do_atrakcji"] -= dt
                if s["bezruch"] < 30:              # stojącej myszki nie gryzie
                    s["do_ugryzienia"] -= dt
                    s["do_nitki"] -= dt
            if (s["etap"] == "zycie" and not s["karton_zabrany"] and s["czas_zycia"] > CZAS_PRZED_KARTONEM
                    and not s["odskok"]):
                etap("idzie_po_karton")
            elif s["etap"] == "zycie" and s["ps"] and s["ps"].zamykanie is None and not s["odskok"]:
                zamknij_okno()                 # zostało otwarte okno - idzie je zamknąć
            elif s["etap"] == "zycie" and s["pop"] and not s["ps"] and not s["run"] and not s["odskok"]:
                etap("idzie_siadac")           # popcorn zrobiony - idzie oglądać
            elif (s["etap"] == "zycie" and wolny and ogladasz and s["pop_byl"] != s["ogl"].klucz
                  and not s["ps"] and not s["odskok"] and s["klikniecia"] == 0):
                # oglądasz coś od dłuższego czasu - robi sobie popcorn w PowerShellu
                s["pop_byl"] = s["ogl"].klucz
                s["pop"] = {"klucz": s["ogl"].klucz, "t": 0.0}
                s["sesja"] = "popcorn"
                m = s["mon_sesji"] = spokojny_monitor() or monitor_przy(pajak.x, pajak.y)
                s["cel_klawiszy"] = (m.left + min(640, m.w * 0.45), m.bottom - min(400, m.h * 0.42))
                dymek("0_0 !!", 1.0)
                etap("idzie_do_klawiszy")
            elif s["etap"] == "zycie" and s["karmienie"] and not s["odskok"]:
                zacznij_karmienie()            # ktoś dał mu plik z menu "Feed spider"
            elif (s["etap"] == "zycie" and wolny and not s["odskok"] and s["do_litery"] <= 0 and wejscie.litera
                  and time.time() - wejscie.litera[1] < 1.5):
                # właśnie piszesz - idzie po ostatnią literkę (z pól na hasła nigdy)
                miejsce, haslo = gdzie_piszesz(wejscie.litera[2])
                s["do_litery"] = random.uniform(*CO_ILE_LITERA)
                if not haslo:
                    s["cel_litery"] = miejsce or tuple(pozycja_myszy())
                    s["okno_litery"] = wejscie.litera[2]
                    dymek("!?", 0.7)
                    etap("po_litere")
            elif s["etap"] == "zycie" and wolny and spi_myszka and not s["po_bezruchu"] and not s["odskok"]:
                # myszka stoi od dawna: idzie w kąt jak najdalej od niej i tka ogromną pajęczynę
                s["po_bezruchu"] = True
                mx, my = pozycja_myszy()
                rogi = [(m.left, m.top, 1, 1, m) for m in MONITORY] + [(m.right, m.top, -1, 1, m) for m in MONITORY] \
                    + [(m.left, m.bottom, 1, -1, m) for m in MONITORY] + [(m.right, m.bottom, -1, -1, m) for m in MONITORY]
                rx, ry, kx_, ky_, m = max(rogi, key=lambda r: math.hypot(r[0] - mx, r[1] - my))
                promien = int(min(470, m.h * 0.42))
                s["siec"] = None
                s["kat_sieci"] = (rx + kx_ * promien * 0.82, ry + ky_ * promien * 0.82, promien)
                s["cel"] = s["kat_sieci"][:2]
                dymek("...!", 1.0)
                etap("idzie_tkac")
            elif spi_myszka and s["po_bezruchu"] and wolny:
                pass                               # siedzi w swojej sieci, dopóki nie wrócisz
            # WYŁĄCZONE (może się jeszcze przydać): mała pajęczyna z nudów, gdy robi w kółko to samo.
            # Duża pajęczyna po 6 minutach bez ruchu myszki nadal działa (blok wyżej).
            # elif (s["etap"] == "zycie" and wolny and not s["siec"] and s["nuda"] > s["prog_nudy"]
            #       and not s["odskok"]):
            #     # ciągle to samo... robi sobie pajęczynę
            #     m = spokojny_monitor() or monitor_przy(pajak.x, pajak.y)
            #     s["cel"] = (random.uniform(m.left + 220, m.right - 220), random.uniform(m.top + 220, m.bottom - 240))
            #     dymek("0101?", 0.9)
            #     etap("idzie_tkac")
            elif s["etap"] == "zycie" and wolny and s["muchy"] and not s["odskok"] and s["klikniecia"] == 0:
                s["proby"] = 0
                dymek(random.choice(["!?", "FLY", "0_0 !!"]), 0.9)
                etap("mucha_skrada")
            elif (s["etap"] == "zycie" and wolny and s["muzyka"] > 5 and s["do_tanca"] <= 0 and not s["odskok"]
                  and not ogladasz and s["klikniecia"] == 0):
                s["do_tanca"] = random.uniform(*CO_ILE_TANIEC)
                s["taniec_t"] = random.uniform(10.0, 16.0)
                dymek("\u266a !!", 0.9)
                etap("tanczy")
            elif (s["etap"] == "zycie" and wolny and s["do_atrakcji"] <= 0 and not s["odskok"] and not ogladasz
                  and s["klikniecia"] == 0):
                s["do_atrakcji"] = random.uniform(*CO_ILE_ATRAKCJA)
                if not s["worek_atrakcji"]:
                    s["worek_atrakcji"] = random.sample(ATRAKCJE, len(ATRAKCJE))
                atrakcja = s["worek_atrakcji"].pop()
                if atrakcja == "mucha":
                    s["muchy"].append(Mucha(monitor_przy(pajak.x, pajak.y)))
                elif atrakcja == "wylinka" and not s["wylinka"]:
                    etap("wylinka")
                elif atrakcja == "jajo" and not s["jajo"] and not s["male"]:
                    etap("jajo_sklada")
                elif atrakcja == "okno":
                    cichy = spokojny_monitor()
                    okna = okna_do_siedzenia([cichy] if cichy else MONITORY) or okna_do_siedzenia(MONITORY)
                    if okna:
                        s["siad"] = {"okno": random.choice(okna[:3]), "jazda": None, "x": None, "pauza": 0.0}
                        dymek("0101?", 0.8)
                        etap("okno_idzie")
                    else:
                        s["do_atrakcji"] = 4.0         # nie ma na czym usiąść - niech wymyśli coś innego
            elif s["etap"] == "zycie" and wolny and s["do_ugryzienia"] <= 0 and not s["odskok"]:
                s["do_ugryzienia"] = random.uniform(*CO_ILE_GRYZIE)
                etap("poluje")
            elif (s["etap"] == "zycie" and wolny and s["do_nitki"] <= 0 and not s["odskok"] and not ogladasz
                  and s["bezruch"] < 30):
                s["do_nitki"] = random.uniform(*CO_ILE_NITKA)
                mx_, my_ = pozycja_myszy()
                m_ = monitor_przy(mx_, my_)
                if my_ - m_.top > 260:                 # kursor musi być dość nisko, żeby było gdzie się huśtać
                    s["nitka"] = {"m": m_, "ax": max(m_.left + 80, min(m_.right - 80, mx_)), "ay": m_.top, "L": 20.0}
                    s["cel"] = (s["nitka"]["ax"], m_.top + 30)
                    etap("nitka_idzie")
            elif (s["etap"] == "zycie" and s["karton_zabrany"] and not s["odskok"] and s["klikniecia"] == 0
                  and not s["pulapka"] and not s["klatka"] and not ogladasz):     # przy kartonie / klatce nie
                # co jakiś czas idzie po PowerShella i coś w nim wpisuje
                s["do_sesji"] -= dt
                if s["do_sesji"] <= 0:
                    s["do_sesji"] = random.uniform(*PRZERWA_MIEDZY_SESJAMI)
                    s["sesja"] = "plik" if random.random() < SZANSA_PLIKU else "przekaska"
                    if s["pamietnik"] and random.random() < 0.4:
                        s["sesja"] = "pamietnik"       # zapisuje w pamiętniku, co ostatnio robił
                        os.makedirs(FOLDER_DANYCH, exist_ok=True)
                    if (s["czas_zycia"] > MIN_CZAS_ZAMOWIENIA and time.time() - s["rywal_ostatni"] > 420
                            and random.random() < SZANSA_ZAMOWIENIA):
                        s["sesja"] = "zamowienie"      # zamawia sobie drugiego pająka
                    cichy = spokojny_monitor()
                    m = s["mon_sesji"] = cichy or monitor_przy(pajak.x, pajak.y)
                    s["nuda"] += 15            # kolejne takie samo zajęcie nudzi
                    zam = s["sesja"] == "zamowienie"
                    eks = (not zam and random.random() < SZANSA_EKSPLORATORA and eksplorator_mozliwy())
                    www = None if (eks or zam) else (nowa_przegladarka(m) if random.random() < SZANSA_PRZEGLADARKI else None)
                    if eks:
                        # Win+E: otwiera Eksplorator plików i się w nim schowa
                        s["sesja"] = "eksplorator"
                        s["cel_klawiszy"] = (m.left + min(640, m.w * 0.45), m.bottom - min(400, m.h * 0.42))
                        etap("idzie_do_klawiszy")
                    elif www:
                        # idzie po swoją przeglądarkę, poczytać o pająkach
                        www.x, www.y = m.centerx - www.szer / 2 - 80, m.top + m.h * 0.08
                        s["www"] = www
                        s["www_p"] = {"j": 0, "czekaj": 0.8, "enter": False}
                        s["cel"] = (www.x + www.szer / 2, www.y + 290)
                        etap("www_czeka")
                    elif random.random() < SZANSA_WIN_R or (cichy is not None and cichy.right < SZER - 5):
                        # (okna nie przeciąga zza krawędzi przez monitor, na którym siedzisz)
                        # tym razem otwiera PowerShella sam: Win+R i "powershell"
                        s["cel_klawiszy"] = (m.left + min(640, m.w * 0.45), m.bottom - min(400, m.h * 0.42))
                        etap("idzie_do_klawiszy")
                    else:
                        etap("wychodzi_po_okno")

        # =============== zamówiony pająk ===============
        elif e == "rywal":
            r = s["rywal"]
            r["t"] += dt
            rt, f = r["t"], r["f"]
            pul = s["pulapka"]
            p2 = r["p2"]

            def r_faza(nowa):
                r["f"], r["t"] = nowa, 0.0

            if f == "czeka":
                pajak.kat_cel = 40 * math.sin(rt * 1.4)        # rozgląda się, czy już jedzie
                if rt > 5.0:
                    m = spokojny_monitor() or monitor_przy(pajak.x, pajak.y)
                    for _ in range(60):
                        bx = random.uniform(m.left + 320, m.right - 320)
                        by = random.uniform(m.top + 260, m.bottom - 280)
                        if math.dist((bx, by), (pajak.x, pajak.y)) > 300:
                            break
                    r["m"] = m
                    s["pulapka"] = {"x": bx, "y": by, "linia": by - kh * 0.12, "t": 0.0, "przes": (0.0, 0.0),
                                    "zamkniety": True, "napis": None, "napis_t": 0.0}
                    dymek("?!", 0.9)
                    r_faza("spada")

            elif f in ("spada", "trzesie"):
                pajak.idz_do(pul["x"] - 230, pul["y"] + 60, 300, dt)
                pajak.patrz_na(pul["x"], pul["y"])
                if f == "trzesie":
                    sila = 2 + rt * 5
                    pul["przes"] = (random.uniform(-sila, sila), random.uniform(-sila / 2, sila / 2))
                    if rt > 1.5:
                        pul["przes"] = (0.0, 0.0)
                        pul["zamkniety"] = False                  # pudełko otwarte
                        p2 = r["p2"] = Pajak(wczytaj_braille("pajak.txt"), pul["x"], pul["y"])
                        p2.sciany = sciany
                        p2.ustaw_skale(0.85)
                        r["s2"] = pul["linia"] + p2.zasieg + 10
                        r["k2"] = pul["linia"] - p2.zasieg * 0.75
                        p2.postaw(pul["x"], r["s2"])
                        p2.kat = p2.kat_cel = 0.0
                        r_faza("otwiera")
                elif rt > 0.9:
                    r_faza("trzesie")

            elif f == "otwiera":
                pajak.patrz_na(pul["x"], pul["y"])
                if rt > 0.7:
                    r_faza("wychodzi")

            elif f == "wychodzi":
                pajak.patrz_na(pul["x"], pul["y"])
                p2.y = r["s2"] + (r["k2"] - r["s2"]) * wygladzenie(min(1.0, rt / 2.4))
                if rt > 2.6:
                    dymek(random.choice(["0_0", "?!?!", "!?"]), 1.0)
                    r["dur"] = random.uniform(14.0, 22.0)
                    r["c1"] = r["c2"] = None
                    r_faza("chodza")

            elif f == "chodza":
                m = r["m"]
                for sp, klucz, v in ((pajak, "c1", 125), (p2, "c2", 160)):
                    if r[klucz] is None or sp.idz_do(*r[klucz], v, dt):
                        r[klucz] = (random.uniform(m.left + 150, m.right - 150), random.uniform(m.top + 150, m.bottom - 170))
                if rt > r["dur"]:
                    pajak.chwyt = {}
                    r["poke"] = 0.0
                    r_faza("zaczepia")

            elif f == "zaczepia":
                p2.idz_do(pajak.x + 75, pajak.y + 15, 380, dt)
                pajak.patrz_na(p2.x, p2.y)
                if math.dist((p2.x, p2.y), (pajak.x, pajak.y)) < 140:
                    r["poke"] += dt
                    if int(r["poke"] * 2.2) != int((r["poke"] - dt) * 2.2):
                        p2.stuknij(PRZEDNIE[1], pajak.x, pajak.y, powrot=0.22)
                    if r["poke"] > 1.9:
                        dymek("!!!!", 1.0, KOLOR_ZLY)
                        r["a"], r["b"] = (pajak.x, pajak.y), (p2.x, p2.y)
                        pajak.chwyt = {}
                        p2.chwyt = {}
                        r_faza("klotnia")
                elif rt > 12:
                    r_faza("klotnia")
                    r["a"], r["b"] = (pajak.x, pajak.y), (p2.x, p2.y)

            elif f == "klotnia":
                # przepychanka: oba się trzęsą i szturchają
                r["a"] = (pajak.x, pajak.y) if rt < dt * 1.5 else r["a"]
                pajak.x = r["a"][0] + 9 * math.sin(rt * 26)
                p2.x = r["b"][0] - 9 * math.sin(rt * 26 + 1.0)
                pajak.patrz_na(p2.x, p2.y)
                p2.patrz_na(pajak.x, pajak.y)
                if int(rt * 4) != int((rt - dt) * 4):
                    (pajak if int(rt * 4) % 2 else p2).stuknij(PRZEDNIE[int(rt * 4) % 2], *(
                        (p2.x, p2.y) if int(rt * 4) % 2 else (pajak.x, pajak.y)), powrot=0.15)
                if int(rt * 2) != int((rt - dt) * 2):
                    dymek(random.choice(["NO!!1", "!!!!", "11!!", "0101!"]), 0.7, KOLOR_ZLY)
                if rt > 3.5:
                    pajak.chwyt = {}
                    p2.chwyt = {}
                    r["b"] = (p2.x, p2.y)
                    dymek("!!!!!!", 1.0, KOLOR_ZLY)
                    r_faza("wpycha")

            elif f == "wpycha":
                # stary łapie nowego i wpycha go do pudełka
                cel_ = (pul["x"], r["k2"])
                a = wygladzenie(min(1.0, rt / 2.4))
                p2.x = r["b"][0] + (cel_[0] - r["b"][0]) * a
                p2.y = r["b"][1] + (cel_[1] - r["b"][1]) * a
                dx_, dy_ = cel_[0] - r["b"][0], cel_[1] - r["b"][1]
                d_ = math.hypot(dx_, dy_) or 1
                if rt < 2.4:
                    pajak.x, pajak.y = p2.x - dx_ / d_ * 110, p2.y - dy_ / d_ * 110
                    pajak.patrz_na(p2.x, p2.y)
                    p2.kat_cel = 14 * math.sin(rt * 18)
                    if int(rt * 2.5) != int((rt - dt) * 2.5):
                        pajak.stuknij(PRZEDNIE[int(rt * 5) % 2], p2.x, p2.y, powrot=0.2)
                else:
                    pajak.patrz_na(pul["x"], pul["y"])
                    p2.kat_cel = 0.0
                    pajak.chwyt = {}
                    # wpada do środka
                    p2.y = r["k2"] + (pul["linia"] + p2.zasieg + 10 - r["k2"]) * wygladzenie(min(1.0, (rt - 2.4) / 1.1))
                    if rt > 3.6:
                        pul["zamkniety"] = True               # klap!
                        r_faza("zamyka")

            elif f == "zamyka":
                pajak.patrz_na(pul["x"], pul["y"])
                trzesie = rt > 0.5 and (rt % 1.0) < 0.35
                pul["przes"] = (random.uniform(-4, 4), random.uniform(-2, 2)) if trzesie else (0.0, 0.0)
                if trzesie and pul["napis_t"] <= 0:
                    pul["napis"], pul["napis_t"] = random.choice(["!!!!", "0101!", "?!?!", "LET ME OUT!!1"]), 0.8
                if rt > 2.2:
                    r["p2"] = None
                    znajdz_kosz()
                    pul["przes"] = (0.0, 0.0)
                    pul["uwiezienie"] = 0.0
                    pul["napis"], pul["napis_t"] = "LET ME OUT!!1", 5.0
                    pajak.chwyt = {}
                    dymek("hmph", 1.0)
                    s["rywal"] = None
                    etap("niesie_do_kosza")                   # dalej jak z pudełkiem z pułapki: niesie je do Kosza

        # =============== Eksplorator plików ===============
        elif e == "eks_czeka":
            ex = s["eks"]
            pajak.kat_cel = 10 * math.sin(t * 4)
            if ex is None or ex.blad:
                if ex:
                    ex.zamknij()
                s["eks"] = None
                dymek(random.choice(["?!?!", "0_0"]), 0.9)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6
            elif ex.gotowy and t > 0.8:
                s["ek"] = {"c": None, "pauza": 0.0, "p": 0, "tt": 0.0}
                dymek("0101!", 0.8)
                etap("eks_wchodzi")

        elif e == "eks_wchodzi":
            # podchodzi do krawędzi okna
            ex, ek = s["eks"], s["ek"]
            if "brama" not in ek:
                r_ = ex.prost
                if r_.inflate(-120, -120).collidepoint(pajak.x, pajak.y):
                    ek["brama"] = ((pajak.x, pajak.y), r_.center)          # okno otworzyło się na nim
                else:
                    ek["brama"] = brama_okna(r_, monitor_przy(*r_.center), (pajak.x, pajak.y))
            if pajak.idz_do(*ek["brama"][0], 430, dt) or t > 9:
                pajak.patrz_na(*ek["brama"][1])
                if abs(roznica_katow(pajak.kat, pajak.kat_cel)) < 12 or t > 10:
                    ek["skad"] = (pajak.x, pajak.y)
                    dymek("*squeeze*", 1.0)
                    etap("eks_wlazi")

        elif e == "eks_wlazi":
            # przeciska się do środka: maleje, a okno drga
            ex, ek = s["eks"], s["ek"]
            a = wygladzenie(t / 1.2)
            pajak.x = ek["skad"][0] + (ek["brama"][1][0] - ek["skad"][0]) * a
            pajak.y = ek["skad"][1] + (ek["brama"][1][1] - ek["skad"][1]) * a
            pajak.ustaw_skale(1 - (1 - SKALA_W_OKNIE) * a, plynnie=True)
            ex.trzes(3 if 0.2 < t < 0.9 else 0)
            if t > 1.2:
                ex.trzes(0)
                ek["koniec"] = random.uniform(6.0, 10.0)
                s["eks_od"] = time.time()
                etap("eks_lazi")

        elif e == "eks_lazi":
            # w środku: łazi po folderach i szuka much
            ex, ek = s["eks"], s["ek"]
            r_ = ex.prost
            wn = pygame.Rect(r_.left + min(300, r_.w // 3), r_.top + 190, 10, 10).union(
                pygame.Rect(r_.right - 120, r_.bottom - 110, 10, 10))
            if ek["pauza"] > 0:
                ek["pauza"] -= dt
            elif ek["c"] is None:
                ek["c"] = (random.uniform(wn.left, wn.right), random.uniform(wn.top, wn.bottom))
            elif pajak.idz_do(*ek["c"], 210, dt):
                ek["c"], ek["pauza"] = None, random.uniform(0.5, 1.0)
                gx_, gy_ = pajak.na_ekran(pajak.pysk)
                pajak.stuknij(random.choice(PRZEDNIE), gx_ + random.uniform(-20, 20), gy_ - 26, powrot=0.15)
                dymek(random.choice(["flies?", "no flies", "0101?", "*sniff*", "boring"]), 0.8)
            if t > ek["koniec"]:
                ek["p"], ek["tt"] = 0, 0.0
                etap("eks_siega")

        elif e == "eks_siega":
            # sięga od środka do "minimalizuj" - ledwo dosięga
            ex, ek = s["eks"], s["ek"]
            bx, by = ex.przycisk("min")
            noga = pajak.nogi[PRZEDNIE[1]]
            dlugosc = noga.udo + noga.golen

            def pod_przyciskiem(k):
                return bx - noga.biodro[0], by - noga.biodro[1] + dlugosc * k

            ek["tt"] += dt
            tt = ek["tt"]

            def minelo(chwila):
                return tt - dt <= chwila < tt

            if ek["p"] == 0:
                if pajak.idz_do(*pod_przyciskiem(1.16), 210, dt) or t > 8:
                    pajak.kat_cel = 0.0
                    if abs(roznica_katow(pajak.kat, 0.0)) < 5:
                        ek["p"], ek["tt"] = 1, 0.0
            else:
                pajak.kat_cel = 0.0
                k = {1: 1.16, 2: 1.09, 3: 1.09 - 0.12 * wygladzenie(tt / 0.7)}[ek["p"]]
                cx_, cy_ = pod_przyciskiem(k)
                drzy = {1: 0.0, 2: 1.2, 3: 2.0}[ek["p"]]
                pajak.x = cx_ + random.uniform(-drzy, drzy)
                pajak.y += (cy_ - pajak.y) * min(1.0, dt * 9)
                if minelo(0.2) or (ek["p"] == 2 and minelo(0.75)):
                    pajak.chwyt = {}
                    pajak.stuknij(PRZEDNIE[1], bx, by)         # noga wyciąga się do przycisku...
                if ek["p"] == 1 and minelo(0.45):
                    dymek("hnng..", 0.8)                        # ...i nie dosięga
                if ek["p"] == 2 and minelo(0.45):
                    dymek("HNNNG!!", 0.9)
                if ek["p"] < 3 and tt > 1.2:
                    pajak.chwyt = {}
                    ek["p"], ek["tt"] = ek["p"] + 1, 0.0
                elif ek["p"] == 3 and tt > 1.0:
                    dymek("*click*", 0.7)
                    ek["skad"] = (pajak.x, pajak.y)
                    pajak.chwyt = {}
                    ex.minimalizuj()                           # okno zwija się razem z nim
                    etap("eks_min")

        elif e in ("eks_min", "eks_wraca"):
            # leci razem z oknem: do przycisku na pasku zadań albo z powrotem
            ex, ek = s["eks"], s["ek"]
            a = min(1.0, t / 0.25)
            a = wygladzenie(a if e == "eks_min" else 1 - a)
            (px_, py_), _ = ex.pasek
            pajak.x = ek["skad"][0] + (px_ - ek["skad"][0]) * a
            pajak.y = ek["skad"][1] + (py_ - ek["skad"][1]) * a
            pajak.kat = pajak.kat_cel = 0.0
            pajak.ustaw_skale(max(0.05, SKALA_W_OKNIE * (1 - a)) + 1e-6 * random.random())
            if t > 0.25:
                if e == "eks_min":
                    ek["koniec"], ek["nast"], ek["h"] = random.uniform(*UKRYTY_W_OKNIE), random.uniform(2.0, 4.0), 0.0
                    etap("eks_w_pasku")
                else:
                    pajak.ustaw_skale(SKALA_W_OKNIE)
                    ek["p"] = 0
                    ek.pop("brama", None)
                    dymek("!!", 0.6)
                    etap("eks_wychodzi")
                    s["eks_od"] = time.time()

        elif e == "eks_w_pasku":
            # siedzi zminimalizowany na pasku zadań i co chwilę zza niego wygląda
            ex, ek = s["eks"], s["ek"]
            (px_, py_), (nx_, ny_) = ex.pasek
            tt = t - ek["nast"]
            ek["h"] = wygladzenie(min(tt / 0.35, (2.6 - tt) / 0.3)) if 0 <= tt < 2.6 else 0.0
            if tt >= 2.6:
                ek["nast"], ek["wyjrzal"] = t + random.uniform(2.5, 5.0), False
            pajak_widoczny = ek["h"] > 0.02
            if pajak_widoczny:
                if not ek.get("wyjrzal"):
                    ek["wyjrzal"] = True
                    pajak.ustaw_skale(0.36)
                    dymek(random.choice(["0_0", "?", "shh", "..."]), 2.0)
                d_ = pajak.zasieg * (0.62 * ek["h"] - 0.45)
                pajak.x, pajak.y = px_ + nx_ * d_, py_ + ny_ * d_
                w_glab = math.degrees(math.atan2(-nx_, -ny_))
                pajak.kat = pajak.kat_cel = w_glab + 24 * math.sin(tt * 3.2)
                if tt < 0.4:
                    pajak.postaw(pajak.x, pajak.y)
            elif t > ek["koniec"]:
                ex.przywroc()
                etap("eks_wraca")

        elif e == "eks_wychodzi":
            # podchodzi od środka do krawędzi przy X i wyłazi, rosnąc
            ex, ek = s["eks"], s["ek"]
            r_ = ex.prost
            if "brama" not in ek:
                ek["brama"] = brama_okna(r_, monitor_przy(*r_.center), (r_.right + 200, r_.top + 150))
            if ek["p"] == 0:
                if pajak.idz_do(*ek["brama"][1], 300, dt) or t > 6:
                    ek["p"], ek["tt"], ek["skad"] = 1, 0.0, (pajak.x, pajak.y)
                    dymek("*squeeze*", 0.8)
            else:
                ek["tt"] += dt
                a = wygladzenie(ek["tt"] / 1.0)
                pajak.patrz_na(*ek["brama"][0])
                pajak.x = ek["skad"][0] + (ek["brama"][0][0] - ek["skad"][0]) * a
                pajak.y = ek["skad"][1] + (ek["brama"][0][1] - ek["skad"][1]) * a
                pajak.ustaw_skale(SKALA_W_OKNIE + (1 - SKALA_W_OKNIE) * a, plynnie=True)
                ex.trzes(3 if 0.15 < ek["tt"] < 0.7 else 0)
                if ek["tt"] > 1.0:
                    ex.trzes(0)
                    pajak.ustaw_skale(1.0, plynnie=True)
                    s["eks_t"] = 0.0
                    etap("eks_zamyka")

        elif e == "eks_zamyka":
            # wyszedł - zamyka za sobą okno krzyżykiem
            ex = s["eks"]
            bx, by = ex.przycisk("x")
            pajak.kat_cel = 0.0
            pajak.idz_do(bx, by - pajak.pysk[1] + 8, 420, dt, obracaj=False)
            if math.dist((pajak.x, pajak.y), (bx, by - pajak.pysk[1] + 8)) < 12 or t > 8:
                s["eks_t"] += dt
                if s["eks_t"] < dt * 1.5:
                    pajak.stuknij(PRZEDNIE[1], bx, by, powrot=0.3)
                if s["eks_t"] > 0.4:
                    ex.zamknij()
                    s["eks"] = None
                    pajak.chwyt = {}
                    dymek("*slam*", 0.9)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.8

        elif e == "eks_wygnany":
            if t < dt * 1.5:
                ex = s["eks"]
                if ex is not None:
                    (ex.zwolnij if s["ek"].get("zostaw") else ex.zamknij)()
                    s["eks"] = None
                dymek(random.choice(["!!!!", "11!!", "NO!!1"]), 1.2, KOLOR_ZLY)
                m = monitor_przy(pajak.x, pajak.y)
                for _ in range(40):
                    s["cel"] = (random.uniform(m.left + 120, m.right - 120), random.uniform(m.top + 120, m.bottom - 140))
                    if math.dist(s["cel"], (pajak.x, pajak.y)) > 450:
                        break
            if pajak.skala < 1:
                pajak.ustaw_skale(min(1.0, pajak.skala + dt * 3), plynnie=True)
            if pajak.idz_do(*s["cel"], 900, dt) or t > 3:
                pajak.ustaw_skale(1.0, plynnie=True)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6

        # =============== muchy ===============
        elif e == "mucha_skrada":
            if not s["muchy"]:
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6
            else:
                mu = s["lup"] = min(s["muchy"], key=lambda q: math.dist((q.x, q.y), (pajak.x, pajak.y)))
                d_ = math.dist((mu.x, mu.y), (pajak.x, pajak.y))
                strefy.append(pajak.trafiony)
                if any(r_ == "down" and pajak.trafiony(x_, y_) for r_, x_, y_ in klik):
                    s["klikniecia"] += 1
                    dymek(random.choice(ODGLOSY_KLIKNIECIE), 0.7)
                    etap("zycie")                          # przeszkodziłeś mu
                    s["cel"], s["postoj"] = None, 0.6
                elif mu.tryb == "siedzi":
                    if d_ < 250:
                        pajak.patrz_na(mu.x, mu.y)
                        if abs(roznica_katow(pajak.kat, pajak.kat_cel)) < 14:
                            s["skok"] = {"cel": (mu.x, mu.y), "skad": None}
                            etap("mucha_skok")
                    else:
                        pajak.idz_do(mu.x, mu.y, 330 if d_ > 520 else 150, dt)    # im bliżej, tym ciszej
                else:
                    pajak.patrz_na(mu.x, mu.y)             # śledzi ją wzrokiem i powoli się zbliża
                    if d_ > 420 and mu.tryb == "lata":
                        pajak.idz_do(mu.x, mu.y, 140, dt)
                if s["etap"] == "mucha_skrada" and (t > 30 or pajak.zablokowany and t > 8):
                    for q in s["muchy"]:
                        q.tryb = "odlatuje"
                    dymek("...", 1.0)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 1.0

        elif e == "mucha_skok":
            mu, sk = s["lup"], s["skok"]
            kier = math.atan2(sk["cel"][1] - pajak.y, sk["cel"][0] - pajak.x)
            if t < 0.6:
                # przysiada i kręci odwłokiem, jak kot przed skokiem
                pajak.kat_cel += math.sin(t * 46) * 2.4
                pajak.x -= math.cos(kier) * 26 * dt
                pajak.y -= math.sin(kier) * 26 * dt
                if mu not in s["muchy"]:
                    etap("mucha_skrada")
                elif t > 0.4 and s["skok"].get("los") is None:
                    sk["los"] = random.random()
                    if sk["los"] < 0.33 and s["proby"] < 3:
                        mu.sploszona()                     # zauważyła go!
            else:
                if sk["skad"] is None:
                    sk["skad"] = (pajak.x, pajak.y)
                    dl_ = math.dist(sk["skad"], sk["cel"]) - abs(pajak.pysk[1]) * 0.7
                    sk["do"] = (pajak.x + math.cos(kier) * dl_, pajak.y + math.sin(kier) * dl_)
                    if sciany.przecina(sk["skad"], sk["do"]):
                        sk["do"] = sk["skad"]              # ściana - nie przeskoczy
                a = min(1.0, (t - 0.6) / 0.17)
                pajak.x = sk["skad"][0] + (sk["do"][0] - sk["skad"][0]) * a
                pajak.y = sk["skad"][1] + (sk["do"][1] - sk["skad"][1]) * a
                if a >= 1:
                    if mu in s["muchy"] and mu.tryb == "siedzi" and math.dist(
                            pajak.na_ekran(pajak.pysk), (mu.x, mu.y)) < 90:
                        mu.tryb, mu.t = "owinieta", 0.0
                        dymek("GOTCHA!!1", 0.9)
                        etap("mucha_owija")
                    else:
                        s["proby"] += 1
                        dymek(random.choice(["?!", "!?!?", "grrr"]), 0.8)
                        if s["proby"] > 4:
                            for q in s["muchy"]:
                                q.tryb = "odlatuje"
                        etap("mucha_skrada" if s["proby"] <= 4 else "zycie")
                        s["cel"], s["postoj"] = None, 1.0

        elif e == "mucha_owija":
            # owija ją w pajęczynę, obracając przednimi nogami
            mu = s["lup"]
            mu.x, mu.y = pajak.na_ekran((0, pajak.pysk[1] - 18))
            mu.kat += 520 * dt
            mu.owiniecie = min(1.0, t / 2.2)
            if int(t * 7) != int((t - dt) * 7):
                pajak.stuknij(PRZEDNIE[int(t * 7) % 2], mu.x + random.uniform(-9, 9), mu.y + random.uniform(-6, 6),
                              powrot=0.05)
            if t > 2.5:
                pajak.chwyt = {}
                pajak.chwyc(trzymanie)
                etap("mucha_je")

        elif e == "mucha_je":
            mu = s["lup"]
            mu.x, mu.y = pajak.na_ekran((random.uniform(-2, 2), pajak.pysk[1] - 12))
            pajak.kat_cel = pajak.kat + 5 * math.sin(t * 14)
            if int(t * 4) != int((t - dt) * 4):
                s["okruchy"].append([mu.x, mu.y, random.uniform(-90, 90), random.uniform(-160, -30), 0.0,
                                     random.choice(".,'*")])
            if t > 0.3 and t - dt <= 0.3 or t > 1.6 and t - dt <= 1.6:
                dymek("nom nom", 0.9)
            if t > 2.8:
                if mu in s["muchy"]:
                    s["muchy"].remove(mu)
                s["lup"], pajak.chwyt = None, {}
                dymek(ODGLOS_BEKNIECIE, 1.3)
                etap("zycie")
                s["cel"], s["postoj"], s["zajecie"], s["zajecie_t"] = None, 2.6, "czysci", 0.3

        # =============== wylinka ===============
        elif e == "wylinka":
            strefy.append(pajak.trafiony)
            pajak.kat_cel = pajak.kat + (4 + 9 * t) * math.sin(t * 34)
            if t < dt * 1.5:
                dymek("too tight..", 1.4)
            if t > 2.0 and s["wylinka"] is None:
                s["wylinka"] = Wylinka(pajak, tlo)
                dymek("*pop*", 1.0)
                for _ in range(10):
                    s["okruchy"].append([pajak.x, pajak.y, random.uniform(-200, 200), random.uniform(-260, 0), 0.0, "'"])
                s["cel"] = None
            if t > 2.0:
                if s["cel"] is None:
                    s["cel"] = losowy_punkt()
                if pajak.idz_do(*s["cel"], 520, dt) or t > 4.0:
                    pajak.patrz_na(*s["wylinka"].srodek) if s["wylinka"] else None
                    if t > 4.0:
                        dymek("new skin. who dis", 1.6)
                        etap("zycie")
                        s["cel"], s["postoj"] = None, 1.8

        # =============== jaja ===============
        elif e == "jajo_sklada":
            if s["jajo"] is None:
                s["jajo"] = {"x": pajak.x, "y": pajak.y, "rosnie": 0.0, "t": 0.0,
                             "czas": random.uniform(*CZAS_JAJA), "skad": (pajak.x, pajak.y)}
                dymek("...", 1.2)
            j = s["jajo"]
            # krąży wokół kokonu i dokłada nitki
            kat_ = t * 2.3
            r_ = 95 * min(1.0, t / 0.8)
            pajak.x, pajak.y = w_monitorze(j["skad"][0] + math.cos(kat_) * r_, j["skad"][1] + math.sin(kat_) * r_,
                                           monitor_przy(*j["skad"]))
            pajak.patrz_na(j["x"], j["y"])
            j["rosnie"] = min(1.0, t / 4.2)
            if int(t * 5) != int((t - dt) * 5) and t > 0.8:
                pajak.stuknij(PRZEDNIE[int(t * 5) % 2], j["x"] + random.uniform(-20, 20),
                              j["y"] + random.uniform(-24, 24), powrot=0.06)
            if t > 4.6:
                pajak.chwyt = {}
                dymek("mine <3", 1.4)
                etap("zycie")
                s["cel"], s["postoj"] = None, 1.2

        # =============== taniec do Twojej muzyki ===============
        elif e == "tanczy":
            strefy.append(pajak.trafiony)
            if "taniec_xy" not in s or t < dt * 1.5:
                m = monitor_przy(pajak.x, pajak.y)          # całe nogi mają się zmieścić na ekranie
                s["taniec_xy"] = (pajak.x, pajak.y)
                s["taniec_cel"] = (max(m.left + 230, min(m.right - 230, pajak.x)),
                                   max(m.top + 270, min(m.bottom - 240, pajak.y)))
                s["takt"] = 0.0
            glosno = min(1.0, s["poziom"] / max(0.02, s["poziom_max"]))
            s["takt"] += dt * (3.2 + 2.2 * glosno)
            takt = s["takt"]
            wej_ = min(1.0, t / 0.8)
            x0, y0 = (a + (b - a) * wygladzenie(wej_) for a, b in zip(s["taniec_xy"], s["taniec_cel"]))
            pajak.x = x0 + math.sin(takt) * 46 * wej_
            pajak.y = y0 - abs(math.sin(takt * 2)) * (10 + 34 * glosno) * wej_
            pajak.kat_cel = math.sin(takt) * 26
            if int(takt / math.pi * 2) != int((takt - dt * 4) / math.pi * 2):
                # raz jedna, raz druga noga w górę
                n_ = PRZEDNIE[int(takt / math.pi * 2) % 2]
                gx_, gy_ = pajak.na_ekran((pajak.nogi[n_].dom[0] * 1.15, pajak.nogi[n_].dom[1] * 1.12))
                pajak.stuknij(n_, gx_, gy_, powrot=0.12)
            if random.random() < dt * (1.2 + 4 * glosno):
                s["iskry"].append([pajak.x + random.uniform(-90, 90), pajak.y - 60, random.uniform(-25, 25),
                                   random.uniform(-110, -60), 0.0, random.choice("\u266a\u266b"),
                                   random.choice([(120, 220, 255), (255, 170, 230), (255, 230, 120), (160, 255, 160)]), 1.5])
            kliknal = any(r_ == "down" and pajak.trafiony(x_, y_) for r_, x_, y_ in klik)
            if kliknal or t > s["taniec_t"] or s["cisza"] > 2.0:
                pajak.chwyt = {}
                s["klikniecia"] += 1 if kliknal else 0
                dymek("?!" if kliknal else "*bow*", 1.0)
                etap("zycie")
                s["cel"], s["postoj"] = None, 1.0

        # =============== głaskanie ===============
        elif e == "glaskany":
            strefy.append(pajak.trafiony)
            mx, my = pozycja_myszy()
            pajak.kat_cel += math.sin(t * 9) * 0.8
            if random.random() < dt * 3.2:
                s["iskry"].append([pajak.x + random.uniform(-50, 50), pajak.y - 50, random.uniform(-14, 14),
                                   random.uniform(-80, -50), 0.0, "<3", (255, 120, 160), 1.3])
            if any(r_ == "down" for r_, _, _ in klik):
                s["klikniecia"] += 1
                dymek("?!", 0.7)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6
            elif t > 1.0 and s["glask"][0] < 90 or t > 12:
                s["klikniecia"] = 0
                s["do_ugryzienia"] = max(s["do_ugryzienia"], 150.0)      # pogłaskany nie gryzie
                dymek("<3", 1.0, (255, 120, 160))
                etap("za_toba")

        elif e == "za_toba":
            # chodzi za myszką jak piesek
            strefy.append(pajak.trafiony)
            mx, my = pozycja_myszy()
            d_ = math.dist((mx, my), (pajak.x, pajak.y))
            if d_ > 165:
                pajak.idz_do(mx, my, min(620, 160 + d_ * 1.1), dt)
            else:
                pajak.patrz_na(mx, my)
            if random.random() < dt * 0.35:
                dymek(random.choice(["<3", "wait 4 me", "hi"]), 0.9, (255, 120, 160))
            if s["glask"][0] > 300:
                etap("glaskany")
            elif any(r_ == "down" for r_, _, _ in klik) or t > 11:
                s["klikniecia"] += 1 if t <= 11 else 0
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.8

        # =============== siada na Twoim oknie ===============
        elif e == "okno_idzie":
            r_ = s["siad"]["okno"].prostokat()
            if r_ is None or t > 12 or pajak.zablokowany:
                dymek("?!", 0.7)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6
            else:
                if s["siad"]["x"] is None:
                    s["siad"]["x"] = max(90.0, min(r_.w - 200.0, pajak.x - r_.left))
                if pajak.idz_do(r_.left + s["siad"]["x"], r_.top - 62, 440, dt):
                    s["siad"]["jazda"] = Jazda(r_.topleft)
                    s["siad"]["koniec"] = random.uniform(13.0, 22.0)
                    s["siad"]["pauza"] = 1.5
                    dymek(random.choice(["mine now", "hi", "nice window"]), 1.2)
                    etap("okno_siedzi")

        elif e == "okno_siedzi":
            si = s["siad"]
            r_ = si["okno"].prostokat()
            strefy.append(pajak.trafiony)
            spadl = any(q == "down" and pajak.trafiony(x_, y_) for q, x_, y_ in klik)
            if r_ is None:
                spadl = True                               # zamknąłeś / zwinąłeś okno spod niego
            else:
                dx_, dy_, strzasniety = si["jazda"].ruch(r_.topleft, dt)
                if dx_ or dy_:
                    pajak.przesun(dx_, dy_)                 # jedzie razem z oknem
                    if not s["dymek"]:
                        dymek(random.choice(["wheee!!1", "WHOA", "faster!!"]), 0.8)
                spadl = spadl or strzasniety
                pajak.kat_cel = 180.0                      # głową w dół: zagląda do okna
                if si["pauza"] > 0:
                    si["pauza"] -= dt
                    if si["pauza"] <= 0:
                        si["x"] = random.uniform(90, max(95, r_.w - 200))
                        if random.random() < 0.5:
                            # puka w pasek tytułu
                            gx_, gy_ = pajak.na_ekran(pajak.pysk)
                            pajak.stuknij(random.choice(PRZEDNIE), gx_ + random.uniform(-25, 25), r_.top + 16, powrot=0.12)
                            dymek(random.choice(["*tap tap*", "whatcha doing", "0_0", "boring"]), 1.1)
                elif pajak.idz_do(r_.left + si["x"], r_.top - 62, 120, dt, obracaj=False):
                    si["pauza"] = random.uniform(1.0, 2.6)
            if spadl:
                pajak.chwyt = {}
                s["spad"] = {"vx": random.uniform(-160, 160), "vy": -260.0, "t": 0.0}
                dymek("AAAA!!1", 1.2, KOLOR_ZLY)
                etap("spada")
            elif t > si["koniec"]:
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.3

        elif e == "spada":
            sp = s["spad"]
            m = monitor_przy(pajak.x, pajak.y)
            if pajak.skala < 1:
                pajak.ustaw_skale(min(1.0, pajak.skala + dt * 2.5), plynnie=True)
            if sp["t"] <= 0:
                sp["vy"] += 2300 * dt
                pajak.x = max(m.left + 60, min(m.right - 60, pajak.x + sp["vx"] * dt))
                pajak.y += sp["vy"] * dt
                pajak.kat += 420 * dt
                pajak.kat_cel = pajak.kat
                if pajak.y > m.bottom - 85:
                    pajak.y = m.bottom - 85
                    sp["t"] = dt
                    dymek("@_@", 1.5)
                    for _ in range(8):
                        s["okruchy"].append([pajak.x, pajak.y + 40, random.uniform(-260, 260),
                                             random.uniform(-300, -80), 0.0, random.choice("*.'")])
            else:
                sp["t"] += dt
                pajak.kat_cel = pajak.kat + 10 * math.sin(sp["t"] * 12)
                if sp["t"] > 1.6:
                    pajak.ustaw_skale(1.0, plynnie=True)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.4

        # =============== pajęczyna ===============
        elif e == "idzie_tkac":
            if pajak.idz_do(*s["cel"], 320, dt):
                if s["kat_sieci"]:
                    s["siec"] = Siec(pajak.x, pajak.y, s["kat_sieci"][2], ramiona=17, kregi=11, potrzeba=6,
                                     promien_rwania=0.36)
                    s["kat_sieci"] = None
                else:
                    s["siec"] = Siec(pajak.x, pajak.y, 175)
                etap("tka")

        elif e == "tka":
            siec = s["siec"]
            if siec is None:
                etap("zycie")
            else:
                if siec.utkane < len(siec.nici):
                    czas_tkania = 22 if siec.ogromna else 7
                    siec.utkane = min(len(siec.nici), siec.utkane + dt * len(siec.nici) / czas_tkania)
                    pajak.idz_do(*siec.srodek_nici(int(siec.utkane)), 800 if siec.ogromna else 520, dt)
                elif pajak.idz_do(siec.x, siec.y, 220, dt) and siec.ogromna:
                    s["nuda"], s["prog_nudy"] = 0.0, random.uniform(*NUDA)
                    dymek("...", 1.2)
                    s["chrap"] = 0.0
                    etap("spi")
                elif not siec.ogromna and pajak.idz_do(siec.x, siec.y, 220, dt):
                    s["nuda"], s["prog_nudy"] = 0.0, random.uniform(*NUDA)
                    dymek(random.choice(["!!", "*0101*"]), 1.0)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 5.0   # siada na środku i odpoczywa
                    s["zajecie"], s["zajecie_t"] = "czysci", 1.0

        # =============== własna przeglądarka ===============
        elif e == "www_czeka":
            www = s["www"]
            if www is None:
                etap("zycie")
            elif pajak.idz_do(*s["cel"], 300, dt):
                pajak.kat_cel = 0.0
                if www.gotowy:
                    s["www_p"]["kotwica"] = None
                    etap("www_pisze")
                elif t > 30:
                    www.blad = True

        elif e == "www_pisze":
            www, p = s["www"], s["www_p"]
            kx, ky = www.kursor()
            if miejsce_do_pisania(p, kx, ky, dt):
                p["czekaj"] -= dt
            if p["czekaj"] <= 0:
                slowo = "spiders"
                if p["j"] < len(slowo):
                    www.wpisz(slowo[p["j"]])
                    p["j"] += 1
                    pajak.stuknij(noga_do(kx), kx + 4, ky, powrot=0.06)
                    p["czekaj"] = random.uniform(0.15, 0.32)
                    if p["j"] == len(slowo):
                        p["czekaj"] = 0.9
                else:
                    www.enter()
                    pajak.stuknij(noga_do(kx + 20), kx + 20, ky, powrot=0.15)
                    pajak.chwyt = {}
                    etap("www_czyta")
                    p.update(przewin=2.5, ile=0, strona=False)

        elif e == "www_czyta":
            www, p = s["www"], s["www_p"]
            bok = (www.x + www.szer + 40, www.y + www.wys * 0.55 + math.sin(t * 0.7) * 90)
            m = monitor_przy(www.x + 10, www.y + 10)
            if bok[0] > m.right - 60:
                bok = (m.right - 60, bok[1])
            pajak.idz_do(*bok, 220, dt, obracaj=False)
            pajak.kat_cel = 90.0 + 7 * math.sin(t * 2.2)       # patrzy w stronę tekstu i "wodzi oczami"
            if www.artykul:
                if not p["strona"]:
                    p["strona"] = True
                    dymek("!!!!", 1.0)
                p["przewin"] -= dt
                if p["przewin"] <= 0:
                    p["ile"] += 1
                    p["przewin"] = random.uniform(2.2, 3.4)
                    www.przewin(random.randint(200, 340))
                    gx_, gy_ = bok[0] - 190, bok[1]
                    pajak.stuknij(PRZEDNIE[p["ile"] % 2], gx_, gy_ + random.uniform(-60, 60), powrot=0.25)
                    if random.random() < 0.6:
                        dymek(random.choice(["???", "!!", "8!!", "0101", "11!!", "?!"]), 1.1)
            if p["ile"] >= 10 or t > 55:
                pajak.chwyt = {}
                p["zamyk_t"] = 0.0
                etap("www_zamyka")

        elif e == "www_zamyka":
            www, p = s["www"], s["www_p"]
            bx, by = www.przycisk_x()
            if pajak.idz_do(bx - 25, by + 195, 340, dt):
                pajak.kat_cel = 0.0
                if abs(roznica_katow(pajak.kat, 0.0)) < 5:
                    if p["zamyk_t"] == 0.0:
                        pajak.stuknij(PRZEDNIE[1], bx, by, powrot=0.3)
                    p["zamyk_t"] += dt
                    if p["zamyk_t"] > 0.45:
                        www.zamknij()
                        s["www"] = None
                        pajak.chwyt = {}
                        etap("zycie")
                        s["cel"], s["postoj"] = None, 0.8

        # =============== sen w wielkiej sieci ===============
        elif e == "spi":
            if not pajak.chwyt:
                pajak.chwyc({n: (g.dom[0] * 0.55, g.dom[1] * 0.55) for n, g in pajak.nogi.items()})
            siec = s["siec"]
            pajak.kat_cel = pajak.kat + 1.5 * math.sin(t * 1.7)          # oddycha
            mx, my = pozycja_myszy()
            if siec is None or math.hypot(mx - pajak.x, my - pajak.y) < 95:
                pajak.chwyt = {}
                dymek(random.choice(["!?!?", "0_0", "!!!!"]), 1.0)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.7

        # =============== popcorn i seans ===============
        elif e in ("idzie_siadac", "oglada"):
            pop, ogl = s["pop"], s["ogl"]
            strefy.append(pajak.trafiony)
            sploszony = any(r_ == "down" and pajak.trafiony(x_, y_) for r_, x_, y_ in klik)
            if pop is None or sploszony or ogl.klucz != pop["klucz"]:
                s["pop"] = None
                pajak.chwyt = {}
                dymek("!!!!" if sploszony else "???", 0.9)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.4
            else:
                co = ogl.prost
                mon = monitor_przy(*co.center)
                cichy = spokojny_monitor()
                if cichy is not None:
                    # na drugim monitorze, po stronie bliższej temu, co oglądasz
                    x_ = cichy.right - 260 if cichy.centerx < mon.centerx else cichy.left + 260
                    siedzi = (x_, max(cichy.top + 220, min(cichy.bottom - 260, co.centery)))
                else:
                    # jeden monitor: trochę z boku i niżej
                    x_ = co.right + 200 if co.right + 330 < mon.right else mon.right - 220
                    siedzi = (x_, mon.bottom - 240)
                if e == "idzie_siadac":
                    if pajak.idz_do(*siedzi, 320, dt) or pajak.zablokowany:
                        etap("oglada")
                else:
                    pajak.patrz_na(*co.center)
                    gx_, gy_ = pajak.na_ekran(pajak.pysk)
                    dx_, dy_ = gx_ - pajak.x, gy_ - pajak.y
                    d_ = math.hypot(dx_, dy_) or 1
                    kubel = (gx_ + dx_ / d_ * 55, gy_ + dy_ / d_ * 55)
                    pop["kubel"] = kubel
                    if int(t / 1.7) != int((t - dt) / 1.7):
                        pajak.stuknij(random.choice(PRZEDNIE), kubel[0] + random.uniform(-12, 12), kubel[1] - 16,
                                      powrot=0.25)
                        for _ in range(3):
                            s["okruchy"].append([gx_, gy_, random.uniform(-70, 70), random.uniform(-130, -20), 0.0,
                                                 random.choice("oO*")])
                        if random.random() < 0.12:
                            dymek(random.choice(["!!", "??", "0_0", "11!!", "*pop*"]), 1.2)

        # =============== ugryzienie ===============
        elif e == "nitka_idzie":
            n = s["nitka"]
            pajak.kat_cel = 0.0
            if pajak.idz_do(*s["cel"], 650, dt) or t > 6:
                pajak.chwyt = {}
                dymek("0101", 0.7)
                etap("nitka_spada")

        elif e in ("nitka_spada", "nitka_wisi", "nitka_w_gore"):
            n = s["nitka"]
            mx, my = pozycja_myszy()
            mx, my = max(n["m"].left, min(n["m"].right, mx)), max(n["m"].top, min(n["m"].bottom, my))
            cel_L = max(130.0, min(n["m"].h * 0.75, my - n["ay"] - 95))        # zatrzymuje się tuż nad kursorem
            if e == "nitka_spada":
                n["L"] += (cel_L - n["L"]) * min(1.0, dt * 2.2)
                amp = 0.18 + 0.30 * min(1.0, t / 2.0)
                if t > 2.2:
                    etap("nitka_wisi")
            elif e == "nitka_wisi":
                n["ax"] += (mx - n["ax"]) * min(1.0, dt * 1.6)                  # idzie za kursorem
                n["L"] += (cel_L - n["L"]) * min(1.0, dt * 3.0)
                amp = 0.50 if t < 4.0 else 0.50 * max(0.0, 1 - (t - 4.0) / 2.0)
                if math.dist(pajak.na_ekran((0, 0)), (mx, my)) < 70 and t > 0.8:
                    dymek("!!", 0.8)                                              # kursor za blisko - ucieka w górę
                    etap("nitka_w_gore")
                elif t > 7.0:
                    etap("nitka_w_gore")
            else:
                n["L"] = max(0.0, n["L"] - dt * 420)
                amp = 0.15
                if n["L"] <= 5:
                    pajak.postaw(n["ax"], n["ay"] + 25)
                    pajak.kat = pajak.kat_cel = 0.0
                    s["nitka"] = None
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.8
            if s["nitka"] is not None:
                th = amp * math.sin(t * 2.6 + (0.0 if e != "nitka_w_gore" else 1.0))
                pajak.x = n["ax"] + n["L"] * math.sin(th)
                pajak.y = n["ay"] + n["L"] * math.cos(th)
                pajak.kat = pajak.kat_cel = 180.0 + math.degrees(th) * 0.6

        elif e == "poluje":
            mx, my = pozycja_myszy()
            mx, my = max(0, min(SZER - 1, mx)), max(0, min(WYS - 1, my))
            pajak.idz_do(mx, my, 300 if t < 1.0 else 750, dt)     # najpierw się skrada, potem skok
            if math.dist(pajak.na_ekran(pajak.pysk), (mx, my)) < 45 or math.dist((pajak.x, pajak.y), (mx, my)) < 40:
                dymek("!!1", 0.8, KOLOR_ZLY)
                etap("gryzie")
            elif t > 6:
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.5

        elif e == "gryzie":
            pajak.kat_cel = pajak.kat + 20 * math.sin(t * 40)
            if t > 0.35:
                s["jad"], s["jad_reszta"] = CZAS_JADU, [0.0, 0.0]
                s["jad_kat"] = random.choice([0.0, math.pi]) + random.uniform(-0.5, 0.5)
                etap("zycie")
                s["postoj"], s["zajecie"], s["cel"] = 0.0, None, losowy_punkt()
                s["predkosc"] = PREDKOSC_SPACERU[1]                # ucieka zadowolony

        # =============== klatka ===============
        elif e == "w_rece":
            strefy.append(pajak.trafiony)
            klatka = s["klatka"]
            nad = klatka is not None and klatka.rect().collidepoint(pozycja_myszy())
            skala = SKALA_W_KLATCE if nad else 1.0
            if skala != pajak.skala:
                pajak.ustaw_skale(skala)
            if not pajak.chwyt:
                pajak.chwyc({n: (g.dom[0] * 0.6, g.dom[1] * 0.6) for n, g in pajak.nogi.items()})
            if wejscie.trzymany:
                mx, my = pozycja_myszy()
                przes = (0.0, 0.0) if nad else s["niesienie"]
                a = min(1.0, dt * 16)
                pajak.x += (mx + przes[0] - pajak.x) * a
                pajak.y += (my + przes[1] - pajak.y) * a
                pajak.kat_cel = 12 * math.sin(t * 7)
            else:
                pajak.chwyt = {}
                if nad:
                    pajak.x, pajak.y = klatka.x, klatka.y
                    pajak.postaw(pajak.x, pajak.y)
                    dymek("?!?!", 1.0)
                    s["cel"], s["postoj"] = None, 0.8
                    etap("w_klatce")
                else:
                    pajak.ustaw_skale(1.0)
                    dymek("!!", 0.5)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.4

        elif e == "w_klatce":
            klatka = s["klatka"]
            r = klatka.rect()
            wnetrze = r.inflate(-30, -50)
            strefy.append(lambda x, y, r=r: r.inflate(0, 30).collidepoint(x, y))
            for rodzaj, mx, my in klik:
                if rodzaj != "down":
                    continue
                if pajak.trafiony(mx, my):             # wyjmujesz go z klatki
                    s["niesienie"] = (pajak.x - mx, pajak.y - my)
                    etap("w_rece")
                    break
                if r.inflate(0, 30).collidepoint(mx, my):
                    s["klatka_chwyt"] = (klatka.x - mx, klatka.y - my)
            if s["klatka_chwyt"]:
                if wejscie.trzymany:                   # przenosisz klatkę razem z pająkiem
                    mx, my = pozycja_myszy()
                    nx_, ny_ = mx + s["klatka_chwyt"][0], my + s["klatka_chwyt"][1]
                    dx_, dy_ = nx_ - klatka.x, ny_ - klatka.y
                    klatka.x, klatka.y = nx_, ny_
                    pajak.postaw(pajak.x + dx_, pajak.y + dy_)
                    if s["cel"]:
                        s["cel"] = (s["cel"][0] + dx_, s["cel"][1] + dy_)
                else:
                    s["klatka_chwyt"] = None
            if s["etap"] == "w_klatce":
                # tylko chodzi po klatce
                if s["postoj"] > 0:
                    s["postoj"] -= dt
                else:
                    if s["cel"] is None:
                        zx = max(0, wnetrze.w / 2 - pajak.zasieg * 0.9)
                        zy = max(0, wnetrze.h / 2 - pajak.zasieg * 0.9)
                        s["cel"] = (klatka.x + random.uniform(-zx, zx), klatka.y + random.uniform(-zy, zy))
                    if pajak.idz_do(*s["cel"], 75, dt):
                        s["cel"], s["postoj"] = None, random.uniform(0.3, 2.0)

        # =============== zmęczony: można go wziąć i wrzucić do kartonu ===============
        elif e == "zmeczony":
            strefy.append(pajak.trafiony)
            if s["dymek"] is None and random.random() < dt * 0.7:
                dymek(random.choice(["zzz", "z z z", ".zZ"]), 1.0)
            wziety = False
            for rodzaj, mx, my in klik:
                if rodzaj == "down" and pajak.trafiony(mx, my):
                    s["niesienie"] = (pajak.x - mx, pajak.y - my)
                    dymek("!?", 0.6)
                    etap("niesiony")
                    wziety = True
                    break
            if not wziety and t > 8:
                # odpoczął - wstaje i ucieka
                s["zmeczenie"] = 0.5
                pajak.chwyt = {}
                dymek("!!", 0.6)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.2

        elif e == "niesiony":
            strefy.append(pajak.trafiony)
            if wejscie.trzymany:
                mx, my = pozycja_myszy()
                tx, ty = mx + s["niesienie"][0], my + s["niesienie"][1]
                a = min(1.0, dt * 16)
                pajak.x += (tx - pajak.x) * a
                pajak.y += (ty - pajak.y) * a
                pajak.kat_cel = 12 * math.sin(t * 7)          # dynda
            else:
                pul = s["pulapka"]
                if pul and pygame.Rect(0, 0, kw, kh).inflate(80, 80).move(
                        pul["x"] - kw / 2, pul["y"] - kh / 2).collidepoint(pajak.x, pajak.y):
                    pul["start"] = (pajak.x, pajak.y)
                    dymek("!!!!", 0.8, KOLOR_ZLY)
                    etap("do_kartonu")
                else:
                    dymek("...", 0.8)
                    etap("zmeczony")           # upuściłeś go obok - śpi dalej

        elif e == "do_kartonu":
            pul = s["pulapka"]
            gora = pul["linia"] - pajak.zasieg * 0.75
            dol = pul["linia"] + pajak.zasieg + 10
            pajak.kat_cel = 0.0
            if t < 0.35:
                a = wygladzenie(t / 0.35)
                pajak.x = pul["start"][0] + (pul["x"] - pul["start"][0]) * a
                pajak.y = pul["start"][1] + (gora - pul["start"][1]) * a
            else:
                pajak.x = pul["x"]
                pajak.y = gora + (dol - gora) * wygladzenie(min(1.0, (t - 0.35) / 1.1))
                if t > 1.55:
                    pul["zamkniety"] = True
                    etap("pulapka_zamyka")

        elif e == "pulapka_zamyka":
            pul = s["pulapka"]
            trzesie = t > 0.6 and (t % 1.1) < 0.35
            pul["przes"] = (random.uniform(-4, 4), random.uniform(-2, 2)) if trzesie else (0.0, 0.0)
            if trzesie and pul["napis_t"] <= 0:
                pul["napis"], pul["napis_t"] = random.choice(["!!!!", "0101!", "?!?!", "11!!", "!!1!"]), 0.8
            if t > 2.5:
                for konsola in list(OTWARTE_KONSOLE):
                    konsola.zamknij()
                s["ps"], s["run"], s["www"], s["eks"] = None, None, None, None
                s["pulapka"]["uwiezienie"] = 0.0
                print("Got it! Now drag the box to the Recycle Bin to throw it away.")
                znajdz_kosz()
                etap("karton_czeka")

        elif e in ("karton_czeka", "karton_niesiony", "do_kosza"):
            pul = s["pulapka"]
            if pul["napis_t"] <= 0 and random.random() < dt * 0.6:
                pul["napis"], pul["napis_t"] = random.choice(["!!!!", "0101!", "?!?!", "11!!", "LET ME OUT!!1"]), 0.9
            trzesie = pul["napis_t"] > 0.5
            pul["uwiezienie"] = pul.get("uwiezienie", 0.0) + dt
            if e == "karton_czeka" and pul["uwiezienie"] > CZAS_W_PUDELKU:
                znajdz_kosz()
                etap("ucieczka")               # siedział za długo - wydostaje się
            elif e == "karton_czeka":
                pul["przes"] = (random.uniform(-3, 3), random.uniform(-1.5, 1.5)) if trzesie else (0.0, 0.0)
                strefy.append(lambda x, y: rect_kartonu().collidepoint(x, y))
                for rodzaj, mx, my in klik:
                    if rodzaj == "down" and rect_kartonu().collidepoint(mx, my):
                        pul["chwyt"] = (pul["x"] - mx, pul["y"] - my)
                        znajdz_kosz()
                        etap("karton_niesiony")
                        break
            elif e == "karton_niesiony":
                strefy.append(lambda x, y: rect_kartonu().collidepoint(x, y))
                if wejscie.trzymany:
                    mx, my = pozycja_myszy()
                    pul["x"], pul["y"] = mx + pul["chwyt"][0], my + pul["chwyt"][1]
                    pul["przes"] = (random.uniform(-2, 2), random.uniform(-1, 1)) if trzesie else (0.0, 0.0)
                else:
                    if nad_koszem():
                        pul["start"] = (pul["x"], pul["y"])
                        etap("do_kosza")
                    else:
                        etap("karton_czeka")
            else:
                # wpada do Kosza: maleje i znika w ikonie
                k = s["kosz"]
                a = wygladzenie(min(1.0, t / 0.45))
                pul["x"] = pul["start"][0] + (k.centerx - pul["start"][0]) * a
                pul["y"] = pul["start"][1] + (k.centery - pul["start"][1]) * a
                pul["skala"] = 1 - a
                pul["przes"] = (0.0, 0.0)
                if t > 0.7:
                    print("Into the Recycle Bin it goes. Bye, spider!")
                    pygame.quit()
                    return

        # =============== wydostaje się i sam wynosi karton do Kosza ===============
        elif e == "ucieczka":
            pul = s["pulapka"]
            linia = pul["y"] - kh * 0.12
            if t < 1.2:
                pul["przes"] = (random.uniform(-7, 7), random.uniform(-4, 4))
                pul["napis"], pul["napis_t"] = "!!!!!!", 0.1
                pajak.postaw(pul["x"], linia + pajak.zasieg + 10)
                pajak.kat = pajak.kat_cel = 0.0
            else:
                pul["przes"], pul["zamkniety"] = (0.0, 0.0), False
                dol, gora = linia + pajak.zasieg + 10, linia - pajak.zasieg * 0.75
                pajak.y = dol + (gora - dol) * wygladzenie(min(1.0, (t - 1.2) / 1.4))
                if t > 2.8:
                    pul["zamkniety"] = True
                    dymek("11!!", 0.9, KOLOR_ZLY)
                    s["zmeczenie"] = 0.0
                    etap("niesie_do_kosza")

        elif e == "niesie_do_kosza":
            # bierze karton przed siebie i maszeruje z nim do Kosza
            pul, kosz = s["pulapka"], s["kosz"]
            dx_, dy_ = kosz.centerx - pul["x"], kosz.centery - pul["y"]
            d = math.hypot(dx_, dy_) or 1
            if not pul.get("trzymany"):
                zasieg_kartonu = abs(karton_wzgl[1])
                if pajak.idz_do(pul["x"] - dx_ / d * zasieg_kartonu, pul["y"] - dy_ / d * zasieg_kartonu, 420, dt):
                    pajak.patrz_na(kosz.centerx, kosz.centery)
                    if abs(roznica_katow(pajak.kat, pajak.kat_cel)) < 6:
                        pul["trzymany"] = True
                        pajak.chwyc(punkty_chwytu)
            else:
                pajak.patrz_na(*kosz.center)
                zasieg_kartonu = abs(karton_wzgl[1])
                cel_ = (kosz.centerx - dx_ / d * zasieg_kartonu, kosz.centery - dy_ / d * zasieg_kartonu)
                pajak.idz_do(*cel_, 200, dt, obracaj=False)
                pul["x"], pul["y"] = pajak.na_ekran(karton_wzgl)
                if math.dist((pul["x"], pul["y"]), kosz.center) < 45:
                    pajak.chwyt = {}
                    pul["start"] = (pul["x"], pul["y"])
                    etap("wrzuca_do_kosza")

        elif e == "wrzuca_do_kosza":
            pul, kosz = s["pulapka"], s["kosz"]
            a = wygladzenie(min(1.0, t / 0.45))
            pul["x"] = pul["start"][0] + (kosz.centerx - pul["start"][0]) * a
            pul["y"] = pul["start"][1] + (kosz.centery - pul["start"][1]) * a
            pul["skala"] = 1 - a
            if t > 0.6:
                s["pulapka"], s["kosz"] = None, None
                dymek(ODGLOS_BEKNIECIE, 1.5)
                etap("zycie")
                s["cel"], s["postoj"] = None, 1.0
                s["klikniecia"], s["cierpliwosc"] = 0, random.randint(*CIERPLIWOSC)

        # =============== złość i gonienie myszki ===============
        elif e == "zlosc":
            pajak.kat_cel = pajak.kat + 25 * math.sin(t * 30)   # trzęsie się ze złości
            if t > 0.9:
                etap("goni")

        elif e == "goni":
            mx, my = pozycja_myszy()
            mx, my = max(0, min(SZER - 1, mx)), max(0, min(WYS - 1, my))
            predkosc = min(1100, 420 + 70 * t)
            if s["obrona_sieci"]:
                predkosc = 750 if t > 0.35 else 0      # chwila na obrót - masz czas pociągnąć
            pajak.idz_do(mx, my, 2200 if s["obrona"] else predkosc, dt,
                         obracaj=not (s["obrona"] and t > 0.25))
            px_, py_ = pajak.na_ekran(pajak.pysk)
            if math.hypot(mx - px_, my - py_) < 55 or math.hypot(mx - pajak.x, my - pajak.y) < 40:
                etap("trzyma")
                pajak.chwyc(trzymanie)
                s["kat_trzymania"] = pajak.kat
            elif s["obrona"] and t > 2.5:
                s["przerwany"], s["obrona"] = s["obrona"], None
                etap("kradnie_x")              # myszka uciekła - przynajmniej zabiera przyciski
            elif s["obrona_sieci"] and t > 2.0 and not wejscie.trzymany:
                s["obrona_sieci"] = False
                etap("zycie")                  # puściłeś sieć - uspokaja się
                s["cel"], s["postoj"] = None, 0.5
            elif t > CZAS_GONITWY:
                s["obrona_sieci"] = False
                etap("zycie")                  # nie złapał - odpuszcza
                s["klikniecia"], s["cierpliwosc"] = 0, random.randint(*CIERPLIWOSC)

        elif e == "trzyma":
            pajak.kat_cel = s["kat_trzymania"] + 22 * math.sin(t * 13)
            zablokuj_mysz(*pajak.na_ekran(pajak.pysk))
            if s["obrona"] and s["wiaz"] and t > 0.25:
                # tym razem nie rzuca: wlecze myszkę w kąt
                mx, my = pozycja_myszy()
                m = monitor_przy(mx, my)
                bx_, by_ = s["ps"].przycisk_x() if s["ps"] else (mx, my)
                rogi = [(m.left + 190, m.top + 170), (m.right - 190, m.top + 170),
                        (m.left + 190, m.bottom - 190), (m.right - 190, m.bottom - 190)]
                s["cel"] = max(rogi, key=lambda r_: math.dist(r_, (bx_, by_)))
                dymek("0101!!", 0.9, KOLOR_ZLY)
                etap("wlecze")
            elif t > (0.25 if s["obrona"] else 0.8 if s["obrona_sieci"] else CZAS_TRZYMANIA):
                etap("rzuca")
                pajak.chwyt = {}
                pajak.kat_cel = pajak.kat
                x0, y0 = pajak.na_ekran(pajak.pysk)
                kx_, ky_ = x0 - pajak.x, y0 - pajak.y
                d = math.hypot(kx_, ky_) or 1
                v = random.uniform(1200, 1600)
                if s["obrona"] and s["ps"]:
                    # rzuca jak najdalej od okna
                    bx_, by_ = s["ps"].przycisk_x()
                    kx_, ky_ = x0 - bx_ + random.uniform(-40, 40), y0 - by_ + 260
                    d = math.hypot(kx_, ky_) or 1
                s["lot"] = [x0, y0, kx_ / d * v, ky_ / d * v, 0.0, 950.0, 0.0]
                s["lot_mon"] = monitor_przy(x0, y0)

        elif e == "wlecze":
            doszedl = pajak.idz_do(*s["cel"], 620, dt)
            zablokuj_mysz(*pajak.na_ekran(pajak.pysk))
            if doszedl or pajak.zablokowany or t > 6:
                s["cel"] = tuple(pajak.na_ekran(pajak.pysk))
                s["kat_trzymania"] = pajak.kat
                pajak.chwyt = {}
                etap("wiaze")

        elif e == "wiaze":
            kx_, ky_ = s["cel"]
            zablokuj_mysz(kx_, ky_)
            pajak.kat_cel = s["kat_trzymania"] + 30 * math.sin(t * 11)
            if int(t * 7) != int((t - dt) * 7):
                pajak.stuknij(PRZEDNIE[int(t * 7) % 2], kx_ + random.uniform(-40, 40),
                              ky_ + random.uniform(-40, 40), powrot=0.08)
            if t > 1.5:
                odblokuj_mysz()
                s["wiezien"] = {"x": kx_, "y": ky_, "t": 0.0, "energia": 0.0, "kier": (0, 0), "zwroty": []}
                s["przerwany"], s["obrona"] = s["obrona"], None
                dymek("11!!", 0.8)
                wznow()                        # i wraca pisać w PowerShellu

        # =============== kradzież literki ===============
        elif e == "po_litere":
            lit = wejscie.litera
            cx_, cy_ = s["cel_litery"]
            pajak.idz_do(cx_, cy_ - pajak.pysk[1], 620, dt, obracaj=t < 0.4 or math.dist((cx_, cy_), (pajak.x, pajak.y)) > 200)
            blisko = math.dist(pajak.na_ekran(pajak.pysk), (cx_, cy_)) < 45 or math.dist((pajak.x, pajak.y), (cx_, cy_)) < 60
            if blisko:
                if lit and time.time() - lit[1] < 8 and lit[2] == s["okno_litery"]:
                    skasuj_znak()
                    s["zdobycz"], wejscie.litera = lit[0], None
                    pajak.stuknij(PRZEDNIE[0], cx_, cy_, powrot=0.2)
                    dymek("!!1", 0.8)
                    m = monitor_przy(cx_, cy_)
                    rogi = [(m.left + 170, m.top + 150), (m.right - 170, m.top + 150),
                            (m.left + 170, m.bottom - 170), (m.right - 170, m.bottom - 170)]
                    s["cel"] = max(rogi, key=lambda r_: math.dist(r_, (cx_, cy_)))
                    etap("niesie_litere")
                else:
                    dymek("???", 0.8)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.6
            elif t > 6 or pajak.zablokowany:
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.6

        elif e == "niesie_litere":
            if pajak.idz_do(*s["cel"], 330, dt) or pajak.zablokowany or t > 10:
                etap("je_litere")

        elif e == "je_litere":
            pajak.kat_cel = pajak.kat + 6 * math.sin(t * 18)
            if int(t * 3) != int((t - dt) * 3):
                gx_, gy_ = pajak.na_ekran(pajak.pysk)
                for _ in range(3):
                    s["okruchy"].append([gx_, gy_, random.uniform(-90, 90), random.uniform(-120, 0), 0.0,
                                         random.choice([s["zdobycz"] or "?", ".", ","])])
                pajak.stuknij(PRZEDNIE[int(t * 3) % 2], gx_, gy_, powrot=0.12)
            if t > 2.6:
                s["zdobycz"] = None
                dymek(random.choice(["*0101*", "!!", "11"]), 0.9)
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.8

        elif e == "rzuca":
            x, y, vx, vy, z, vz, spoczynek = s["lot"]
            x, y = x + vx * dt, y + vy * dt
            vz -= 3000 * dt
            z += vz * dt
            if z <= 0:
                z = 0.0
                if vz < -180:
                    vz = -vz * 0.45          # odbicie
                    vx, vy = vx * 0.7, vy * 0.7
                else:
                    vz = 0.0
                    tarcie = math.exp(-6 * dt)
                    vx, vy = vx * tarcie, vy * tarcie
            m = s["lot_mon"]
            if not m.left <= x < m.right:
                x, vx = max(m.left, min(m.right - 1, x)), -vx * 0.6
            if not m.top <= y < m.bottom:
                y, vy = max(m.top, min(m.bottom - 1, y)), -vy * 0.6
            spoczynek = spoczynek + dt if z == 0 and vz == 0 and math.hypot(vx, vy) < 15 else 0.0
            s["lot"] = [x, y, vx, vy, z, vz, spoczynek]
            zablokuj_mysz(x, max(0, y - z))
            pajak.patrz_na(x, y)
            if spoczynek > 0.25:
                odblokuj_mysz()                # wylądowała - myszka znowu Twoja
                s["lot"] = None
                s["obrona_sieci"] = False
                if s["obrona"]:
                    s["przerwany"], s["obrona"] = s["obrona"], None
                    etap("kradnie_x")          # i teraz zabiera przyciski
                else:
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 0.5
                s["klikniecia"], s["cierpliwosc"] = 0, random.randint(*CIERPLIWOSC)

        # =============== zabranie kartonu ===============
        elif e == "idzie_po_karton":
            if pajak.idz_do(*miejsce_chwytu, 340, dt):
                etap("obraca")

        elif e == "obraca":
            pajak.kat_cel = 90.0
            if t > 0.3 and abs(roznica_katow(pajak.kat, 90.0)) < 2:
                etap("chwyta")
                pajak.chwyc(punkty_chwytu)

        elif e == "chwyta":
            karton_obraz = karton_otw if t < 0.35 else karton_zamk
            if t > 0.35:
                skala_kartonu = 1 + 0.06 * math.sin(min((t - 0.35) / 0.25, 1) * math.pi)
            if t > 0.8:
                etap("ciagnie")

        elif e == "ciagnie":
            karton_obraz = karton_zamk
            szarpniecie = max(0.0, math.sin(t * 7))
            pajak.idz_do(SZER + 10000, pajak.y, 60 + 230 * szarpniecie, dt, obracaj=False)
            bujanie_kartonu = -3 * szarpniecie
            if pajak.na_ekran(karton_wzgl)[0] - kw / 2 > SZER:
                # karton zniknął - teraz przyciąga okno PowerShella z tej samej strony
                s["karton_zabrany"] = True
                s["sesja"] = "plik"
                s["do_sesji"] = random.uniform(*PRZERWA_MIEDZY_SESJAMI)
                przynies_okno(GLOWNY)

        # =============== PowerShell ===============
        elif e == "wychodzi_po_okno":
            # wychodzi za prawą krawędź pulpitu, skąd przyciągnie okno
            if pajak.idz_do(SZER + pajak.zasieg + 60, pajak.y, 420, dt):
                przynies_okno(s["mon_sesji"])

        elif e == "przynosi" and not getattr(s["ps"], "gotowy", True):
            s["ps"].x = pajak.x - chwyt_y - 12  # prawdziwe okno się otwiera - czeka za krawędzią ekranu
            s["ps"].y = pajak.y - s["ps"].wys / 2

        elif e == "przynosi":
            ps = s["ps"]
            cel_x = s["mon_sesji"].centerx - ps.szer / 2
            szarpniecie = max(0.0, math.sin(t * 7))
            pajak.idz_do(-10000, pajak.y, 60 + 230 * szarpniecie, dt, obracaj=False)
            ps.x = pajak.x - chwyt_y - 12
            if ps.x <= cel_x:
                ps.x = cel_x
                pajak.chwyt = {}
                etap("podchodzi")

        elif (e == "podchodzi" and not s["ps"].bez_min and getattr(s["ps"], "gotowy", True)
              and s["ps"].pojawianie is None):
            # okno dopiero co się otworzyło: najpierw wyrywa przycisk pomniejszania
            etap("kradnie_min")

        elif e == "kradnie_min":
            ps = s["ps"]
            if ps is None or ps.zamykanie is not None:
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.8
            else:
                bx, by = ps.przycisk_min()
                pajak.kat_cel = 0.0
                pajak.idz_do(bx, by - pajak.pysk[1], 650, dt, obracaj=False)
                if not ps.bez_min:
                    if math.dist(pajak.na_ekran(pajak.pysk), (bx, by)) < 18:
                        ps.bez_min = True
                        s["min_gdzie"] = "pysk"
                        s["kradziez_t"] = 0.0
                        dymek(random.choice(ODGLOSY_KRADZIEZ), 1.0, KOLOR_ZLY)
                else:
                    s["kradziez_t"] += dt
                    pajak.kat_cel = 18 * math.sin(s["kradziez_t"] * 22)
                    if s["kradziez_t"] > 0.8:
                        s["min_gdzie"] = "plecy"
                        etap("podchodzi")

        elif e == "podchodzi":
            # idzie pod okno, tam gdzie będzie pisał
            kx, ky = s["ps"].kursor()
            if pajak.idz_do(kx + 100, ky + 200, 300, dt):
                pajak.kat_cel = 0.0
                if abs(roznica_katow(pajak.kat, 0.0)) < 4 and getattr(s["ps"], "gotowy", True):
                    if s["sesja"] == "popcorn":
                        polecenia = [POLECENIE_POPCORN]
                    elif s["sesja"] == "zamowienie":
                        polecenia = list(POLECENIA_ZAMOWIENIA)
                    elif s["sesja"] == "przekaska":
                        if not s["worek"]:         # nie powtarza się, dopóki nie przejdzie wszystkich
                            wszystkie = SCENKI + SCENKI_Z_BLEDEM * 2 + SCENKI_Z_TABEM + SCENKI_KOLOROWE + SCENKI_NOWE
                            s["worek"] = random.sample(wszystkie, len(wszystkie))
                        polecenia = list(s["worek"].pop())
                    elif s["sesja"] == "pamietnik":
                        wpisy, s["pamietnik"] = s["pamietnik"][-3:], []
                        polecenia = ['$d = "$env:LOCALAPPDATA\\SpiderFromBox\\diary.txt"']
                        polecenia += [f'Add-Content $d "{w}"' for w in wpisy] + ["Get-Content $d -Tail 6"]
                    else:
                        folder = folder_pulpitu()
                        dom = s["ps"].katalog
                        if os.path.normcase(folder).startswith(os.path.normcase(dom) + os.sep):
                            sciezka = os.path.relpath(folder, dom)
                        else:
                            sciezka = folder
                        if " " in sciezka:
                            sciezka = "'" + sciezka.replace("'", "''") + "'"
                        nazwa = wolna_nazwa(folder)
                        s["plik"] = {"nazwa": nazwa, "folder": folder, "sciezka": None}
                        polecenia = ["cd " + sciezka, f'New-Item {nazwa} -Value "{random.choice(TRESCI_PLIKU)}"']
                    if s["sesja"] != "pamietnik" or True:
                        polecenia = [dodaj_literowke(c) if random.random() < 0.3 else c for c in polecenia]
                    s["pisanie"] = {"polecenia": polecenia, "i": 0, "j": 0, "czekaj": 0.5,
                                    "tryb": "pisze", "noga": 0, "start": 0}
                    etap("pisze")

        elif e == "pisze":
            ps, p = s["ps"], s["pisanie"]
            kx, ky = ps.kursor()
            if miejsce_do_pisania(p, kx, ky, dt):
                p["czekaj"] -= dt
            if p["tryb"] == "pisze" and p["czekaj"] <= 0:
                polecenie = p["polecenia"][p["i"]]
                if p["j"] < len(polecenie):
                    znak = polecenie[p["j"]]
                    if znak == "\x08":                     # poprawia literówkę
                        zauwaza = p["j"] > 0 and polecenie[p["j"] - 1] != "\x08"
                        ps.klawisz("bs")
                        p["j"] += 1
                        pajak.stuknij(noga_do(kx), kx + ps.cw / 2, ky - 4, powrot=0.06)
                        p["czekaj"] = 0.08
                        if zauwaza:
                            dymek(random.choice(["?", "!", "0_0"]), 0.5)
                    elif znak == "\x18":                   # strzałka w górę: poprzednie polecenie
                        ps.klawisz("gora")
                        p["j"] += 1
                        pajak.stuknij(noga_do(kx), kx + ps.cw / 2, ky - 24, powrot=0.15)
                        p["czekaj"] = 0.6
                    elif znak == "\t":                     # Tab dopełnia nazwę
                        ps.klawisz("tab", re.match(r"\[(.*?)\]", polecenie[p["j"] + 1:]).group(1))
                        p["j"] += 3 + len(re.match(r"\[(.*?)\]", polecenie[p["j"] + 1:]).group(1))
                        pajak.stuknij(noga_do(kx - 40), kx - 40, ky + 4, powrot=0.15)
                        p["czekaj"] = 0.8
                        dymek(random.choice(["!!", "11"]), 0.5)
                    else:
                        ps.wpisz(znak)
                        p["j"] += 1
                        p["noga"] = 1 - p["noga"]
                        pajak.stuknij(noga_do(kx), kx + ps.cw / 2, ky - 4, powrot=0.06)
                        p["czekaj"] = random.uniform(0.07, 0.17) * (2 if znak == " " else 1)
                        if p["j"] < len(polecenie) and polecenie[p["j"]] == "\x08" and p["j"] > 0:
                            p["czekaj"] += 0.3                # chwila, zanim zauważy błąd
                else:
                    p["tryb"], p["czekaj"] = "enter", 0.45
            elif p["tryb"] == "enter" and p["czekaj"] <= 0:
                pajak.stuknij(noga_do(kx + 20), kx + 20, ky - 4, powrot=0.15)
                ps.enter()                     # polecenie naprawdę idzie do PowerShella
                p["start"] = len(ps.linie)     # stąd zaczyna się wynik
                p["tryb"] = "wykonuje"
            elif p["tryb"] == "wykonuje" and ps.gotowe() and p.get("blad_i") != p["i"] and BLAD_PS.search(
                    "\n".join(ps.linie[p["start"]:])):
                # czerwony błąd! pająk się wścieka
                p["blad_i"], p["tryb"], p["czekaj"], p["zly_t"] = p["i"], "zly", 1.5, 0.0
                dymek(random.choice(["!!!!", "???", "11!!", "NO!!1"]), 1.3, KOLOR_ZLY)
            elif p["tryb"] == "zly":
                p["zly_t"] += dt
                pajak.kat_cel = 16 * math.sin(p["zly_t"] * 24)
                if p["zly_t"] > 1.4:
                    pajak.kat_cel = 0.0
                    p["tryb"] = "wykonuje"
            elif p["tryb"] == "czyta":
                p["zly_t"] += dt
                pajak.kat_cel = 6 * math.sin(p["zly_t"] * 1.6)
                if p["zly_t"] > 4.5:
                    pajak.chwyt = {}
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 1.0
            elif p["tryb"] == "wykonuje" and ps.gotowe():
                p["i"] += 1
                p["j"] = 0
                if p["i"] < len(p["polecenia"]):
                    p["tryb"], p["czekaj"] = "pisze", 0.7
                elif s["sesja"] == "pamietnik":
                    p["tryb"], p["zly_t"] = "czyta", 0.0     # czyta swoje wspomnienia
                    dymek("*sigh*", 1.0)
                elif s["sesja"] == "zamowienie":
                    pajak.chwyt = {}
                    ps.zamykanie = 0.0                 # zamawia i zamyka okno
                    s["sesja"] = "plik"
                    s["rywal_ostatni"] = time.time()
                    s["rywal"] = {"f": "czeka", "t": 0.0, "p2": None, "c1": None, "c2": None, "poke": 0.0}
                    dymek("0101?", 1.0)
                    etap("rywal")
                elif s["sesja"] == "popcorn":
                    pajak.chwyt = {}
                    dymek("POP!! 11", 1.2)
                    etap("zycie")                  # zamknie okno i pójdzie z popcornem usiąść
                    s["cel"], s["postoj"] = None, 1.4
                elif s["sesja"] == "przekaska":
                    # wynik polecenia to jedzenie - zjada go linijka po linijce, od dołu
                    pajak.chwyt = {}
                    s["jedzenie"] = [i for i in range(p["start"], len(ps.linie)) if ps.linie[i].strip()]
                    s["gryz"] = 0.4
                    etap("je_tekst")
                else:
                    pajak.chwyt = {}
                    plik = s["plik"]
                    sciezka = os.path.join(ps.katalog, plik["nazwa"])
                    if os.path.isfile(sciezka):
                        plik["sciezka"] = sciezka
                        ikona = IkonaPliku(plik["nazwa"], napisy)
                        ikona.x = ps.rect().right + 40 + ikona.szer / 2
                        ikona.y = ps.wiersz_z(plik["nazwa"])
                        if ikona.x + ikona.szer / 2 > SZER - 10:
                            ikona.x = ps.rect().centerx
                            ikona.y = ps.rect().bottom + 40 + ikona.wys / 2
                        s["ikona"] = ikona
                        etap("bierze")
                    else:
                        ps.zamykanie = 0.0     # coś nie wyszło - nie ma pliku, nie ma jedzenia
                        etap("zycie")

        # =============== Win+R ===============
        elif e == "idzie_do_klawiszy":
            if pajak.idz_do(*s["cel_klawiszy"], 380, dt):
                pajak.kat_cel = 0.0
                if abs(roznica_katow(pajak.kat, 0.0)) < 4:
                    drugi = "E" if s["sesja"] == "eksplorator" else "R"
                    s["klawisze"] = {"Win": [pajak.x - 55, pajak.y - 175, False],
                                     drugi: [pajak.x + 55, pajak.y - 175, False]}
                    etap("klawisze")

        elif e == "klawisze":
            k = s["klawisze"]
            drugi = "E" if "E" in k else "R"
            if t > 0.35 and not k["Win"][2]:
                k["Win"][2] = True
                pajak.stuknij(PRZEDNIE[0], k["Win"][0], k["Win"][1])
            if t > 0.6 and not k[drugi][2]:
                k[drugi][2] = True
                pajak.stuknij(PRZEDNIE[1], k[drugi][0], k[drugi][1])
            if drugi == "E":
                if t > 0.85 and s["eks"] is None:
                    s["eks"], s["ek"] = nowe_okno_eksploratora(s["mon_sesji"]), {}
                if t > 1.3:
                    pajak.chwyt = {}
                    s["klawisze"] = None
                    etap("eks_czeka")
            elif t > 0.85 and s["run"] is None:
                m = s["mon_sesji"]
                if PRAWDZIWY_POWERSHELL and not TRYB_OKNA:
                    run = PrawdziweUruchom(pygame.display.get_wm_info().get("window"))
                else:
                    run = OknoUruchom()
                run.x, run.y = m.left + 12, m.bottom - 60 - run.wys   # tam gdzie prawdziwe, nad paskiem zadań
                if not getattr(run, "prawdziwy", False):
                    run.pojawianie = 0.0
                s["run"] = run
            if drugi == "R" and t > 1.3:
                pajak.chwyt = {}
                s["klawisze"] = None
                etap("run_podchodzi")

        elif e == "run_podchodzi":
            kx, ky = s["run"].kursor()
            if pajak.idz_do(kx + 200, ky, 320, dt):
                pajak.kat_cel = 90.0           # głową w lewo, do pola tekstowego
                if abs(roznica_katow(pajak.kat, 90.0)) < 5:
                    s["pisanie_run"] = {"j": 0, "noga": 0, "czekaj": 0.3, "ok": False}
                    etap("run_pisze")

        elif e == "run_pisze":
            run, p = s["run"], s["pisanie_run"]
            kx, ky = run.kursor()
            p.setdefault("miejsce", (kx + 200, ky))
            pajak.idz_do(*p["miejsce"], 160, dt, obracaj=False)
            pajak.kat_cel = 90.0
            if getattr(run, "gotowy", True):
                p["czekaj"] -= dt
            if p["czekaj"] <= 0:
                slowo = "powershell"
                if p["j"] < len(slowo):
                    run.tekst += slowo[p["j"]]
                    p["j"] += 1
                    p["noga"] = 1 - p["noga"]
                    kx, ky = run.kursor()
                    pajak.stuknij(PRZEDNIE[p["noga"]], kx - 4, ky, powrot=0.06)
                    p["czekaj"] = random.uniform(0.07, 0.17)
                elif not p["ok"]:
                    p["ok"] = True
                    pajak.stuknij(PRZEDNIE[0], *run.przycisk_ok())
                    run.ok_wcisniety = True
                    p["czekaj"] = 0.35
                else:
                    # OK - zamiast okna Run pojawia się PowerShell
                    if getattr(run, "prawdziwy", False):
                        run.zamknij()
                    s["run"] = None
                    pajak.chwyt = {}
                    m = s["mon_sesji"]
                    ps = nowe_okno_ps(m)
                    ps.x, ps.y = m.centerx - ps.szer / 2, m.top + m.h * 0.1
                    if not getattr(ps, "prawdziwy", False):
                        ps.pojawianie = 0.0
                    s["ps"] = ps
                    dymek("!!", 0.5)
                    etap("podchodzi")

        # =============== X: kradzież i zamykanie okna ===============
        elif e == "kradnie_x":
            ps = s["ps"]
            if ps is None or ps.zamykanie is not None:
                wznow()
            else:
                bx, by = ps.przycisk_x()
                pajak.kat_cel = 0.0
                pajak.idz_do(bx, by - pajak.pysk[1], 650, dt, obracaj=False)
                if not ps.bez_x:
                    if math.dist(pajak.na_ekran(pajak.pysk), (bx, by)) < 18:
                        ps.bez_x = ps.bez_max = True        # wyrwane: X i powiększanie!
                        s["x_gdzie"] = "pysk"
                        s["kradziez_t"] = 0.0
                        dymek(random.choice(ODGLOSY_KRADZIEZ), 1.0, KOLOR_ZLY)
                else:
                    s["kradziez_t"] += dt
                    pajak.kat_cel = 18 * math.sin(s["kradziez_t"] * 22)   # szarpie się z łupem
                    if s["kradziez_t"] > 0.9:
                        s["x_gdzie"] = "plecy"   # chowa X na plecach i wraca do roboty
                        wznow()

        elif e == "zamyka_okno":
            ps, z = s["ps"], s["zamyk"]
            if ps is None or ps.zamykanie is not None:
                pajak.chwyt = {}
                etap("zycie")
                s["cel"], s["postoj"] = None, 0.8
            else:
                bx, by = ps.przycisk_x()
                z["t"] += dt
                if z["faza"] == "idzie":
                    if pajak.idz_do(bx - 25, by + 195, 380, dt):
                        pajak.kat_cel = 0.0
                        if abs(roznica_katow(pajak.kat, 0.0)) < 5:
                            z["faza"], z["t"] = ("oddaje" if ps.bez_x or ps.bez_min or ps.bez_max else "klika"), 0.0
                elif z["faza"] == "oddaje":
                    # wstawia X z powrotem, żeby było czym zamknąć
                    pajak.idz_do(bx - 25, by + 195, 300, dt, obracaj=False)
                    if z["t"] > 0.4:
                        ps.bez_x = ps.bez_min = ps.bez_max = False
                        dymek(random.choice(["01", "0101"]), 0.5)
                        z["faza"], z["t"] = "klika", 0.0
                else:
                    if not z.get("stuk"):
                        z["stuk"] = True
                        pajak.stuknij(PRZEDNIE[1], bx, by)
                    if z["t"] > 0.12:
                        ps.x_czerwony = True
                    if z["t"] > 0.4:
                        ps.zamykanie = 0.0
                        pajak.chwyt = {}
                        etap("zycie")
                        s["cel"], s["postoj"] = None, 0.8

        # =============== przekąska: zjadanie tekstu z okna ===============
        elif e == "je_tekst":
            ps, jedz = s["ps"], s["jedzenie"]
            while jedz and not ps.linie[jedz[-1]].strip():
                jedz.pop()
            if not jedz:
                dymek(ODGLOS_BEKNIECIE, 1.5)
                zamknij_okno()
            else:
                nr = jedz[-1]
                poz = ps.koniec_linii(nr)
                if poz is None:
                    ps.ustaw_linie(nr, "")     # tej linii nie widać - pomijamy
                else:
                    gx, gy = poz
                    pajak.kat_cel = 0.0
                    pajak.idz_do(gx, gy - pajak.pysk[1], 260, dt, obracaj=False)
                    if (math.dist(pajak.na_ekran(pajak.pysk), poz) < 14
                            and abs(roznica_katow(pajak.kat, 0.0)) < 15):
                        s["gryz"] -= dt
                        if s["gryz"] <= 0:
                            s["gryz"] = random.uniform(0.07, 0.15)
                            tekst = ps.linie[nr].rstrip()
                            n = random.randint(1, 3)
                            ps.ustaw_linie(nr, tekst[:-n])
                            for z in tekst[-n:]:
                                if z.strip():   # zjedzone litery spadają jak okruchy
                                    s["okruchy"].append([gx + random.uniform(-8, 8), gy, random.uniform(-80, 80),
                                                         random.uniform(-150, -40), 0.0, z])
                            if random.random() < 0.1:
                                dymek(random.choice(ODGLOSY_JEDZENIE), 0.5)

        # =============== plik: branie, jedzenie, szarpanie ===============
        elif e == "bierze":
            ikona = s["ikona"]
            pajak.idz_do(ikona.x, ikona.y, 300, dt)
            px_, py_ = pajak.na_ekran(pajak.pysk)
            if math.hypot(ikona.x - px_, ikona.y - py_) < 45:
                if s["plik"].get("rodzaj") == "karma" and not ukryj_plik(s["plik"]["sciezka"]):
                    s["ikona"] = None          # nie da się go wziąć (zniknął? zablokowany?)
                    dymek("???", 1.0)
                    etap("zycie")
                else:
                    ikona.ukryta = False       # prawdziwa ikona znika, a pająk trzyma jej kopię
                    pajak.chwyc(trzymanie)
                    m = monitor_przy(pajak.x, pajak.y)
                    cx_ = pajak.x + random.choice([-1, 1]) * 220
                    s["cel"] = (max(m.left + pajak.zasieg, min(m.right - pajak.zasieg, cx_)),
                                min(m.bottom - pajak.zasieg * 0.6, pajak.y + 160))
                    etap("odnosi")

        elif e in ("odnosi", "je"):
            ikona = s["ikona"]
            strefy.append(lambda x, y: ikona.rect().inflate(16, 16).collidepoint(x, y))
            if e == "odnosi":
                if pajak.idz_do(*s["cel"], 220, dt):
                    etap("je")
            else:
                przed = int(ikona.zjedzone * 8)
                ikona.zjedzone = min(1.0, ikona.zjedzone + dt / CZAS_JEDZENIA)
                if int(ikona.zjedzone * 8) > przed:   # gryz!
                    for _ in range(4):
                        s["okruchy"].append([ikona.x + random.uniform(-20, 20), ikona.y,
                                             random.uniform(-90, 90), random.uniform(-160, -40), 0.0,
                                             random.choice(".,'`")])
                    dymek(random.choice(ODGLOSY_JEDZENIE), 0.5)
                if ikona.zjedzone >= 1:
                    sciezka = s["plik"]["sciezka"]
                    zjadl = True
                    if s["plik"].get("rodzaj") == "karma":
                        # plik od Ciebie ląduje w Koszu - można go stamtąd przywrócić
                        odkryj_plik(sciezka)
                        zjadl = do_kosza(sciezka)
                    elif sciezka and os.path.isfile(sciezka) and os.path.basename(sciezka) == s["plik"]["nazwa"]:
                        os.remove(sciezka)     # własny plik pająka (spider.txt) znika całkiem
                    s["ikona"] = None
                    pajak.chwyt = {}
                    dymek(ODGLOS_BEKNIECIE if zjadl else "???", 1.5)
                    etap("zycie")
                    s["cel"], s["postoj"] = None, 1.5
            if s["ikona"] is not None:
                ikona.x, ikona.y = pajak.na_ekran((0, pajak.pysk[1] - 18))
                for rodzaj, mx, my in klik:
                    if rodzaj == "down" and ikona.rect().inflate(16, 16).collidepoint(mx, my):
                        s["sila"] = 0.0
                        etap("szarpanie")
                        dymek(random.choice(ODGLOSY_SZARPANIE), 0.8, KOLOR_ZLY)

        elif e == "szarpanie":
            # przeciąganie liny: Ty ciągniesz ikonę myszką, pająk ciągnie do siebie
            ikona = s["ikona"]
            mx, my = pozycja_myszy()
            px_, py_ = pajak.na_ekran(pajak.pysk)
            dx, dy = mx - px_, my - py_
            napiecie = math.hypot(dx, dy)
            ux, uy = (dx / napiecie, dy / napiecie) if napiecie > 1 else (0.0, 0.0)
            dl = min(napiecie, 30 + napiecie * 0.35)
            ikona.x, ikona.y = px_ + ux * dl, py_ + uy * dl
            pajak.patrz_na(ikona.x, ikona.y)
            pajak.kat_cel += 6 * math.sin(t * 25)              # szarpie się
            ciag = max(0.0, napiecie - 140) * 1.6              # Ty ciągniesz go do siebie
            opor = 170                                          # on ciągnie w drugą stronę
            ruch = max(-400, min(400, ciag - opor))
            pajak.x = max(0, min(SZER, pajak.x + ux * ruch * dt))
            pajak.y = max(0, min(WYS, pajak.y + uy * ruch * dt))
            if napiecie > 180:
                s["sila"] += dt * min(2.0, (napiecie - 180) / 140)
            else:
                s["sila"] = max(0.0, s["sila"] - dt * 0.6)
            if int(t * 3) != int((t - dt) * 3):
                dymek(random.choice(ODGLOSY_SZARPANIE), 0.4, KOLOR_ZLY)
            puscil = any(r == "up" for r, _, _ in klik) or not wejscie.trzymany
            if s["sila"] >= SILA_DO_WYRWANIA:
                # wyrwany! plik zostaje (plik z menu wraca na swoje miejsce)
                if s["plik"].get("rodzaj") == "karma":
                    odkryj_plik(s["plik"]["sciezka"])
                pajak.chwyt = {}
                s["ikona_wolna"] = [ikona, 2.5]
                s["ikona"] = None
                wkurz_sie()
            elif puscil:
                etap("je")                     # puściłeś - je dalej

        # wyrwana ikona idzie za kursorem, aż ją puścisz, potem chwilę leży
        if s["ikona_wolna"]:
            ikona, zostalo = s["ikona_wolna"]
            if wejscie.trzymany:
                ikona.x, ikona.y = pozycja_myszy()
            else:
                s["ikona_wolna"][1] -= dt
                if s["ikona_wolna"][1] <= 0:
                    s["ikona_wolna"] = None

        wejscie.strefy = strefy
        if pajak_widoczny:
            pajak.aktualizuj(dt)
        if s["rywal"] and s["rywal"].get("p2") is not None:
            s["rywal"]["p2"].aktualizuj(dt)

        # okruchy
        for o in s["okruchy"]:
            o[0] += o[2] * dt
            o[1] += o[3] * dt
            o[3] += 600 * dt
            o[4] += dt
        s["okruchy"] = [o for o in s["okruchy"] if o[4] < 0.7]
        if s["dymek"]:
            s["dymek"][1] -= dt
            if s["dymek"][1] <= 0:
                s["dymek"] = None
        if s["ps"] and s["ps"].zamykanie is not None:
            s["ps"].zamykanie += dt / 0.4
            if s["ps"].zamykanie >= 1:
                s["ps"] = None

        # ---------- rysowanie ----------
        # Czyścimy i odświeżamy tylko miejsca, gdzie coś było albo jest teraz:
        # okno na dwa monitory jest ogromne i odświeżanie całego co klatkę byłoby za wolne.
        for r in poprzednie:
            ekran.fill(tlo, r)
        nowe = []

        if karton_obraz is not None and skala_kartonu > 0.01:
            if karton_trzymany:
                kx, ky = pajak.na_ekran(karton_wzgl)
                ky += bujanie_kartonu
            else:
                kx, ky = karton_x, karton_y
            obraz = karton_obraz
            if abs(skala_kartonu - 1.0) > 0.001:
                obraz = pygame.transform.scale(
                    karton_obraz, (max(1, int(kw * skala_kartonu)), max(1, int(kh * skala_kartonu))))
            nowe.append(ekran.blit(obraz, obraz.get_rect(center=(kx + przes_kartonu[0], ky + przes_kartonu[1]))))

        nowe.extend(sciany.rysuj(ekran))
        if s["wylinka"]:
            nowe.append(s["wylinka"].rysuj(ekran))
        if s["jajo"]:
            j = s["jajo"]
            nowe.append(rysuj_kokon(ekran, j["x"], j["y"], j["rosnie"],
                                    2.5 if j["t"] > j["czas"] - 3 and (j["t"] % 0.8) < 0.45 else 0.0))
        for ma in s["male"]:
            nowe.append(ma["p"].rysuj(ekran, False))
        if s["siec"]:
            nowe.append(s["siec"].rysuj(ekran))
        if s["klatka"]:
            nowe.append(s["klatka"].rysuj_tyl(ekran))

        pul = s["pulapka"]
        if pul:
            pul["t"] += dt
            pul["napis_t"] -= dt
            skala = wygladzenie(min(1.0, pul["t"] / 0.4)) * (1 + 0.12 * math.sin(min(pul["t"], 0.4) / 0.4 * math.pi))
            if pul["zamkniety"] and s["etap"] == "pulapka_zamyka" and s["t"] < 0.3:
                skala = 1 + 0.08 * math.sin(s["t"] / 0.3 * math.pi)   # klap!
            obraz = karton_zamk if pul["zamkniety"] else karton_otw
            skala *= pul.get("skala", 1.0)
            if s["kosz"] is not None:
                k = s["kosz"]
                if s["kosz_rysowany"]:
                    # Kosza nie ma na pulpicie - rysujemy prosty kosz na śmieci
                    pygame.draw.polygon(ekran, (210, 214, 220), [(k.x + 14, k.y + 22), (k.right - 14, k.y + 22),
                                                                 (k.right - 20, k.bottom - 4), (k.x + 20, k.bottom - 4)])
                    pygame.draw.rect(ekran, (170, 176, 186), (k.x + 8, k.y + 12, k.w - 16, 8))
                    for i in range(3):
                        x_ = k.x + 28 + i * 12
                        pygame.draw.line(ekran, (150, 156, 166), (x_, k.y + 28), (x_, k.bottom - 10), 2)
                    nowe.append(k.copy())
                if s["etap"] == "karton_niesiony" and nad_koszem():
                    # jak w Eksploratorze przy upuszczaniu: Kosz się podświetla
                    pygame.draw.rect(ekran, (153, 209, 255), k, 1)
                    nowe.append(k.inflate(2, 2))
            if skala > 0.01:
                if abs(skala - 1) > 0.001:
                    obraz = pygame.transform.scale(obraz, (max(1, int(kw * skala)), max(1, int(kh * skala))))
                nowe.append(ekran.blit(obraz, obraz.get_rect(center=(pul["x"] + pul["przes"][0],
                                                                     pul["y"] + pul["przes"][1]))))
            if pul["napis"] and pul["napis_t"] > 0:
                nowe.append(napisy.pisz(ekran, pul["napis"], pul["x"], pul["y"] - kh * 0.62))

        if s["www"]:
            nowe.append(s["www"].rysuj(ekran, dt))
        if s["eks"]:
            nowe.append(s["eks"].rysuj(ekran, dt))
        if s["ps"]:
            nowe.append(s["ps"].rysuj(ekran, dt))
        if s["run"]:
            nowe.append(s["run"].rysuj(ekran, dt))
        if s["klawisze"]:
            for napis, (kx_, ky_, wcisniety) in s["klawisze"].items():
                nowe.append(rysuj_klawisz(ekran, napisy, kx_, ky_, napis, wcisniety))

        if s["rywal"] and s["rywal"].get("p2") is not None and s["pulapka"]:
            rr, pp = s["rywal"], s["pulapka"]
            wnetrzu = rr["f"] in ("otwiera", "wychodzi") or (
                rr["f"] == "wpycha" and rr["t"] > 2.4) or rr["f"] == "zamyka"
            if wnetrzu:
                ekran.set_clip(pygame.Rect(0, 0, SZER, int(pp["linia"])))
            nowe.append(rr["p2"].rysuj(ekran, rr["f"] in ("klotnia", "wpycha", "zamyka")))
            ekran.set_clip(None)
        if s["nitka"] and s["etap"] in ("nitka_spada", "nitka_wisi", "nitka_w_gore"):
            nn = s["nitka"]
            kon = pajak.na_ekran((0, 40))
            r_ = pygame.draw.line(ekran, (225, 225, 230), (nn["ax"], nn["ay"]), kon, 2)
            nowe.append(r_.inflate(8, 8))
        if pajak_widoczny:
            if s["etap"] == "wychodzi":
                ekran.set_clip(pygame.Rect(0, 0, SZER, int(linia_wnetrza)))
            elif s["etap"] == "ucieczka":
                ekran.set_clip(pygame.Rect(0, 0, SZER, int(s["pulapka"]["y"] - kh * 0.12)))
            elif s["etap"] == "do_kartonu" and s["t"] >= 0.35:
                ekran.set_clip(pygame.Rect(0, 0, SZER, int(s["pulapka"]["linia"])))
            if s["eks"] is not None and (s["etap"] in ("eks_lazi", "eks_siega")
                                         or s["etap"] == "eks_wychodzi" and s["ek"].get("p") == 0):
                # jest W oknie: nic nie wystaje poza jego krawędzie
                ekran.set_clip(s["eks"].prost)
                nowe.append(pajak.rysuj(ekran, zly))
            elif s["eks"] is not None and s["etap"] == "eks_w_pasku":
                # wygląda zza paska zadań
                (px_, py_), (nx_, ny_) = s["eks"].pasek
                ekran.set_clip(pygame.Rect(0, 0, px_, WYS) if nx_ < 0 else pygame.Rect(px_, 0, SZER - px_, WYS) if nx_ > 0
                               else pygame.Rect(0, 0, SZER, py_) if ny_ < 0 else pygame.Rect(0, py_, SZER, WYS - py_))
                nowe.append(pajak.rysuj(ekran, zly))
            else:
                nowe.append(pajak.rysuj(ekran, zly or s["etap"] == "szarpanie"))
            ekran.set_clip(None)

        for mu in s["muchy"]:
            nowe.append(mu.rysuj(ekran))
            if mu.tryb in ("lata", "odlatuje") and mu.zycie % mu.bzyk < 0.5:
                nowe.append(napisy.pisz(ekran, "bzz", mu.x + 26, mu.y - 18, (200, 210, 225)))
        for o in s["iskry"]:
            nowe.append(napisy.pisz(ekran, o[5], o[0] + 5 * math.sin(o[4] * 6), o[1], o[6]))
        if s["klatka"]:
            nowe.append(s["klatka"].rysuj_przod(ekran))        # pręty przed pająkiem
        if s["pop"] and s["etap"] == "oglada" and "kubel" in s["pop"]:
            nowe.append(rysuj_popcorn(ekran, *s["pop"]["kubel"]))
        if s["etap"] == "spi":
            s["chrap"] += dt
            for i, znak in enumerate("zZZ"):
                faza = (s["chrap"] * 0.45 + i / 3) % 1.0
                nowe.append(napisy.pisz(ekran, znak, pajak.x + 70 + faza * 55 + 6 * math.sin(faza * 9),
                                        pajak.y - 40 - faza * 110, (200, 215, 255)))
        if s["zdobycz"] and s["etap"] in ("niesie_litere", "je_litere"):
            gx_, gy_ = pajak.na_ekran(pajak.pysk)
            if s["etap"] == "je_litere":
                gx_ += random.uniform(-3, 3)
            nowe.append(ekran.blit(czcionka_litery.render(s["zdobycz"], False, (255, 220, 70)),
                                   (gx_ - 9, gy_ - 18)))
        w_ = s["wiezien"] or ({"x": s["cel"][0], "y": s["cel"][1], "energia": 0.0, "czas": s["t"]}
                              if s["etap"] == "wiaze" else None)
        if w_:
            ile = min(1.0, w_.get("czas", 1.5) / 1.4)           # pajęczyna powstaje stopniowo
            drgania = min(7, w_["energia"] / 120)
            ox, oy = w_["x"] + random.uniform(-drgania, drgania), w_["y"] + random.uniform(-drgania, drgania)
            nitka = (210, 214, 225)
            promienie = [(ox + math.cos(i * math.pi / 4 + 0.3) * 62, oy + math.sin(i * math.pi / 4 + 0.3) * 62)
                         for i in range(max(2, int(8 * ile)))]
            for q in promienie:
                pygame.draw.line(ekran, nitka, (ox, oy), q, 1)
            for k_ in (0.35, 0.65, 0.9):
                pkt = [(ox + (q[0] - ox) * k_, oy + (q[1] - oy) * k_) for q in promienie]
                if len(pkt) > 2:
                    pygame.draw.lines(ekran, nitka, True, pkt, 1)
            nowe.append(pygame.Rect(int(ox) - 70, int(oy) - 70, 140, 140))
            if s["wiezien"]:
                nowe.append(napisy.pisz(ekran, "SHAKE!", ox, oy + 82, (255, 255, 255)))
        if s["jad"] > 0:
            mx, my = pozycja_myszy()
            nowe.append(napisy.pisz(ekran, f"VENOM {math.ceil(s['jad'])}", mx + 52, my + 30, (70, 230, 90)))

        # plakietka: w oknach pająka Twoja klawiatura jest wyłączona
        proba = time.time() - wejscie.proba < 0.7
        okno = s["ps"]
        if okno and okno.zamykanie is None and okno.pojawianie is None and getattr(okno, "gotowy", True):
            nowe.append(rysuj_brak_klawiatury(ekran, okno.x + okno.szer - 164, okno.y + okno.wys - 50,
                                              czcionka_plakietki, proba))
        www = s["www"]
        if www and www.gotowy:
            nowe.append(rysuj_brak_klawiatury(ekran, www.x + www.szer - 164, www.y + www.wys - 50,
                                              czcionka_plakietki, proba))
        if s["run"]:
            nowe.append(rysuj_brak_klawiatury(ekran, s["run"].x, s["run"].y - 46, czcionka_plakietki, proba))

        # wyrwane przyciski: w pysku, na plecach albo w drodze z powrotem do okna
        if s["ps"] and pajak_widoczny:
            lupy = []
            if s["ps"].bez_x:
                lupy.append((s["x_gdzie"], (22, 45), s["ps"].przycisk_x(), rysuj_x))
            if s["ps"].bez_min:
                lupy.append((s["min_gdzie"], (-22, 45), s["ps"].przycisk_min(), rysuj_min))
            if s["ps"].bez_max:
                lupy.append((s["x_gdzie"], (0, 78), s["ps"].przycisk_max(), rysuj_max))
            for gdzie, na_plecach, cel_, rysuj_lup in lupy:
                plecy = pajak.na_ekran(na_plecach)
                if s["etap"] == "zamyka_okno" and s["zamyk"]["faza"] == "oddaje":
                    e_ = wygladzenie(s["zamyk"]["t"] / 0.4)
                    poz = (plecy[0] + (cel_[0] - plecy[0]) * e_, plecy[1] + (cel_[1] - plecy[1]) * e_)
                elif gdzie == "pysk":
                    poz = pajak.na_ekran(pajak.pysk)
                else:
                    poz = plecy
                nowe.append(rysuj_lup(ekran, *poz))

        if s["ikona"] and not getattr(s["ikona"], "ukryta", False):
            nowe.append(s["ikona"].rysuj(ekran))
        if s["ikona_wolna"]:
            ikona = s["ikona_wolna"][0]
            karma = getattr(ikona, "karma", False)
            if wejscie.trzymany or not karma:      # plik z menu po puszczeniu wraca na swoje miejsce
                nowe.append(ikona.rysuj(ekran))
            if not wejscie.trzymany:
                nowe.append(napisy.pisz(ekran, "you saved it :)" if karma else "it stays on your desktop :)",
                                        ikona.x, ikona.y + ikona.wys / 2 + 14))
        for o in s["okruchy"]:
            nowe.append(napisy.pisz(ekran, o[5], o[0], o[1]))
        if s["lot"]:
            r = max(4, 12 - s["lot"][4] / 40)
            nowe.append(pygame.draw.ellipse(ekran, (40, 40, 40),
                                            (s["lot"][0] - r, s["lot"][1] - r * 0.4, 2 * r, r * 0.8)))
        if s["dymek"] and pajak_widoczny:
            tekst, _, kolor = s["dymek"]
            nowe.append(napisy.pisz(ekran, tekst, max(40, min(SZER - 60, pajak.x)),
                                    pajak.y - 95 * max(0.82, pajak.skala), kolor))

        caly = ekran.get_rect()
        nowe = [r.clip(caly) for r in nowe if r]
        nowe = [r for r in nowe if r.w and r.h]
        pygame.display.update(poprzednie + nowe)
        poprzednie = nowe


if __name__ == "__main__":
    main()
    sys.exit(0)
