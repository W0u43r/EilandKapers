#!/usr/bin/env python3
"""Eilandkapers-server.

Start op de Mac met:  python3 server.py
Open dan op de Mac (tv):  http://localhost:8739/tv
Spelers openen op hun iPad of iPhone het adres dat op de tv staat (of scannen de QR-code).

Alleen Python 3 nodig, geen extra pakketten. De server houdt de spelstand bij,
controleert de spelregels en stuurt elke verandering live (Server-Sent Events)
naar de tv en de iPads en iPhones.
"""
import json
import os
import queue
import random
import socket
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

POORT = int(os.environ.get('POORT', '8739'))
MAP = os.path.dirname(os.path.abspath(__file__))

APPARATEN = ('iPad', 'iPhone', 'telefoon', 'tablet', 'computer')
MAX_SPELERS = 4
MAX_BEMANNING = 12  # zoveel matrozen kan een schip hoogstens hebben
KLEUREN = ['rood', 'blauw', 'groen', 'geel', 'zwart']  # duidelijk verschillend; geen roze/turkoois/bruin
EILANDEN = {  # naam: (prijs, basistol)
    'Palmeiland': (60, 20),
    'Spookeiland': (80, 30),
    'Vulkaaneiland': (100, 40),
    'IJseiland': (120, 50),
}
RONDES_KEUZE = (8, 12, 16, 20, 25, 30, 40)
RONDES_MAX = 60
# 26 vakjes: elk eiland een groepje van 5, met de speciale vakjes ertussen.
NT = 26
SPECIAAL = {0: 'haven', 6: 'schat', 12: 'storm', 13: 'schat', 19: 'markt', 25: 'schat'}
GROEPEN = {'Palmeiland': range(1, 6), 'Spookeiland': range(7, 12), 'Vulkaaneiland': range(14, 19), 'IJseiland': range(20, 25)}
HAVEN_GOUD = 200  # langs de Thuishaven; land je er precies op, dan in één keer het dubbele
START_GOUD = 400
KAARTEN = [  # id, naam, uitleg, gewicht
    ('munten', 'Gouden munten', '+40 goud', 3),
    ('buit', 'Piratenbuit', '+70 goud', 2),
    ('matroos', 'Nieuwe matroos', '+1 bemanning', 2),
    ('wind', 'Gunstige wind', 'Kies zelf je volgende worp', 2),
    ('kaart', 'Schatkaart', '+1 ster', 2),
    ('lek', 'Lek in het schip', '-30 goud', 2),
    ('mijn', 'Zeemijn', 'Leg hem in het geheim op een eigen vakje', 2),
]
BEWAARKAARTEN = {'wind': 'Gunstige wind', 'mijn': 'Zeemijn'}
# Zeeslag (Kapitein): raad waar de aanval komt. De aanvaller kiest in het geheim waar hij
# aanvalt, de verdediger waar hij verdedigt. Goed geraden: verdediger +2, mis: niemand iets. Op Stuurman staat de
# verdediger in 1 op 3 gevechten toevallig op de goede plek (+2). Zo wint de aanvaller 1 op 3 (bij gelijke bemanning).
# Is de verdediger Eilandheer van dat eiland en staat er geen haven of fort, dan krijgt die +1 als hij niet al +2
# kreeg voor de goede plek: de aanvaller wint dan ongeveer 1 op 4.
PLEKKEN = {'voor': 'Voorkant', 'midden': 'Midden', 'achter': 'Achterkant'}
RAAD_TIJD = 30   # seconden om te kiezen; daarna kiest het spel
WORP_TIJD = 20   # seconden om te gooien; daarna gooit het spel
MIJN_PRIJS = 50
LOS_TIJD = 15  # seconden zonder verbinding voor je uit de lobby gaat
# Niveaus: 1 Scheepsmaatje (simpel), 2 Stuurman, 3 Kapitein (alles).
NIVEAUS = {1: 'Scheepsmaatje', 2: 'Stuurman', 3: 'Kapitein'}
REGELS_PAGINAS = {1: 5, 2: 8, 3: 8}  # aantal pagina's spelregels op de tv per niveau (zie tv.html)
MISSIES = [
    ('vulkaan2', 'Bezit 2 vakjes bij Vulkaaneiland'),
    ('slagen2', 'Win 2 zeeslagen'),
    ('fort', 'Bouw een fort'),
    ('rijk', 'Heb 500 goud of meer'),
    ('palm2', 'Bezit 2 vakjes bij Palmeiland'),
    ('spook2', 'Bezit 2 vakjes bij Spookeiland'),
    ('schat2', 'Open 2 keer een schatkist'),
    ('haven1', 'Bouw een haven'),
    ('bem6', 'Heb 6 bemanning of meer'),
    ('vier', 'Bezit 4 vakjes'),
    ('bouw2', 'Bouw 2 havens of forts'),
    ('drie', 'Bezit vakjes bij 3 verschillende eilanden'),
    ('haven3', 'Kom 3 keer langs de thuishaven'),
    ('ijs2', 'Bezit 2 vakjes bij IJseiland'),
]
DUUR = {'buit': 2600,   # milliseconden die de tv nodig heeft voor een animatie
    'beurt': 700, 'worp': 1150, 'stap': 280, 'goud': 800, 'koop': 800, 'bouw': 900,
    'tol': 1000, 'zeeslag': 2000, 'raden': 2400, 'slagworp': 1100, 'mijn': 1800, 'slag': 4200, 'kaart': 2900, 'storm': 1300, 'markt': 800, 'missie': 1500,
    'kraken': 3400, 'krakenuitslag': 5500, 'einde': 1500, 'tekst': 900,
}


def eiland_van(i):
    for e, r in GROEPEN.items():
        if i in r:
            return e
    return None


def eigen_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))  # er wordt niets verstuurd
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return '127.0.0.1'


class Fout(Exception):
    pass


def versie(naam):
    # Versie van een pagina = tijd van de laatste wijziging. Een pagina die een
    # andere versie ziet dan die van zichzelf, laadt zichzelf opnieuw.
    try:
        return str(int(os.stat(os.path.join(MAP, naam)).st_mtime))
    except OSError:
        return '0'


class Spel:
    def __init__(self):
        self.apparaat = {}  # pid -> 'iPad' / 'iPhone' / ...
        self.lock = threading.RLock()
        self.clients = []
        self.spelers = []
        self.nieuw = []
        self.seq = 0
        self.geluid = {'muziek': True, 'effecten': True}  # blijft bewaard tussen spellen
        self.regels = None  # pagina van de spelregels op de tv, of None
        self.niveau = 3  # gekozen door de spelleider in de lobby; blijft bewaard
        self.bord = 'tafel'  # 'tafel' (speelbord op tafel) of 'zee' (vakjes op het water)
        self.nieuw_spel([])

    # ---------- apparaten ----------
    def app(self, p):
        # 'iPad', 'iPhone', ... zoals de spelerspagina het doorgeeft
        return self.apparaat.get(p['pid']) or 'iPad of iPhone'

    def apps(self, ps):
        a = []
        for p in ps:
            if self.app(p) not in a:
                a.append(self.app(p))
        return ' of '.join(a)

    # ---------- basis ----------
    def nieuw_spel(self, spelers):
        self.fase = 'lobby'
        self.spelers = spelers
        self.vakjes = [{'eigenaar': None, 'niveau': 0, 'geplunderd': None, 'schild': False} for _ in range(NT)]
        self.ronde = 1
        self.rondes = 12
        self.beurt = 0
        self.start_beurt = 0
        self.buit = None
        self.keuze = None
        self.worp = 0
        self.kraken = None
        self.uitslag = None
        self.slag = None
        self.slag_nr = getattr(self, 'slag_nr', 0)
        self.mijnen = {}  # vakje -> pid van wie de mijn legde (geheim)
        self.bezig_tot = 0.0
        self.tekst = 'Wacht op spelers…'
        for p in spelers:
            self.reset_speler(p)

    def reset_speler(self, p):
        p.update(goud=START_GOUD, bemanning=4, pos=0, kaarten=[], missies=[], kisten=0,
                 bonus=0, bron={}, slagen=0, langs=0, herworp=False, laatste_aanval=None)

    def speler(self, pid):
        for p in self.spelers:
            if p['pid'] == pid:
                return p
        return None

    def aan_de_beurt(self):
        return self.spelers[self.beurt] if self.spelers and self.fase not in ('lobby', 'einde') else None

    def ev(self, soort, duur=None, **data):
        self.seq += 1
        e = {'seq': self.seq, 'type': soort}
        e.update(data)
        self.nieuw.append(e)
        d = DUUR.get(soort, 900) if duur is None else duur
        self.bezig_tot = max(self.bezig_tot, time.time()) + d / 1000.0

    def sterstand(self):
        # stand direct na een zeeslag, zodat de tv meteen kan laten zien wie sterren wint of verliest
        return {'sterren': {p['pid']: self.sterren(p) for p in self.spelers},
                'missies': {p['pid']: sum(1 for m in p['missies'] if m['klaar']) for p in self.spelers},
                'vakjes': [{'eigenaar': v['eigenaar'], 'niveau': v['niveau']} for v in self.vakjes]}

    def melding(self, tekst):
        # de tv laat elke melding even staan om te lezen (zie LEES in tv.html); zo lang wacht het spel ook
        if tekst and tekst != self.tekst:
            self.bezig_tot = max(self.bezig_tot, time.time()) + min(5000, 900 + 45 * len(tekst)) / 1000.0
        self.tekst = tekst

    def info(self, p, tekst, duur=2200):
        # Een melding die de tv even rustig laat zien voordat de volgende beurt begint.
        self.melding(tekst)
        self.ev('info', duur=duur, pid=p['pid'], tekst=tekst)

    def geef_bonus(self, p, n, bron):
        # losse sterren, met de reden erbij voor de eindtelling
        p['bonus'] += n
        p['bron'][bron] = p['bron'].get(bron, 0) + n

    def rijen(self):
        # onderdelen van de eindtelling die bij dit niveau horen: (sleutel, uitleg)
        r = [('vakjes', 'Vakjes (1 ster per vakje)')]
        if self.niveau >= 2:
            r += [('gebouwen', 'Havens en forts'), ('eilandheer', 'Eilandheer (+2 per eiland)'),
                  ('missie', 'Geheime missies (+2 per missie)')]
        r.append(('schatkaart', 'Schatkaarten'))
        if self.niveau >= 3:
            r.append(('premie', 'Koploper verslagen'))
        if self.niveau >= 2:
            r.append(('kraken', 'Kraken-finale'))
            r.append(('bemanning', 'Bemanning over (1 per 2)'))
        r.append(('rijkst', 'Meeste goud (+2)'))
        return r

    def detail(self, p):
        eigen = [v for v in self.vakjes if v['eigenaar'] == p['pid']]
        d = {'vakjes': len(eigen), 'gebouwen': sum(v['niveau'] for v in eigen),
             'eilandheer': 2 * sum(1 for e in EILANDEN if self.eilandheer(e) == p['pid']),
             'missie': 2 * sum(1 for m in p['missies'] if m['klaar'])}
        for k in ('schatkaart', 'premie', 'kraken', 'bemanning', 'rijkst'):
            d[k] = p['bron'].get(k, 0)
        return d

    # ---------- telling ----------
    def eilandheer(self, eiland):
        if self.niveau < 2:
            return None
        tel = {}
        for i, v in enumerate(self.vakjes):
            if eiland_van(i) == eiland and v['eigenaar']:
                tel[v['eigenaar']] = tel.get(v['eigenaar'], 0) + 1
        for pid, n in tel.items():
            if n >= 3:
                return pid
        return None

    def sterren(self, p):
        n = p['bonus'] + 2 * sum(1 for m in p['missies'] if m['klaar'])
        for v in self.vakjes:
            if v['eigenaar'] == p['pid']:
                n += 1 + (1 if v['niveau'] >= 1 else 0) + (1 if v['niveau'] >= 2 else 0)
        for e in EILANDEN:
            if self.eilandheer(e) == p['pid']:
                n += 2
        return n

    def bron_nu(self, p):
        # waar iemands sterren nu vandaan komen (alleen wat meetelt), voor de tussenstand
        d = {k: n for k, n in self.detail(p).items() if n}
        rest = self.sterren(p) - sum(d.values())
        if rest:
            d['overig'] = rest
        return d

    def tussenstand(self, na):
        # Elke 10 rondes: even laten zien hoe iedereen ervoor staat
        rij = sorted(self.spelers, key=lambda q: (self.sterren(q), q['goud']), reverse=True)
        stand = [{'pid': q['pid'], 'sterren': self.sterren(q), 'goud': q['goud'], 'bemanning': q['bemanning'],
                  'vakjes': sum(1 for v in self.vakjes if v['eigenaar'] == q['pid']),
                  'bron': self.bron_nu(q)} for q in rij]
        self.ev('tussenstand', duur=4000 + 1200 * len(stand), na=na, stand=stand)
        top = [q for q in stand if q['sterren'] == stand[0]['sterren']]
        if len(top) == 1:
            self.melding(f"Tussenstand na {na} rondes: {self.speler(top[0]['pid'])['naam']} staat voor met {top[0]['sterren']} sterren!")
        else:
            self.melding(f"Tussenstand na {na} rondes: {len(top)} kapiteins staan gelijk met {top[0]['sterren']} sterren!")

    def koploper(self):
        if len(self.spelers) < 2:
            return None
        s = sorted(self.spelers, key=self.sterren, reverse=True)
        return s[0]['pid'] if self.sterren(s[0]) > self.sterren(s[1]) else None

    def is_laatste(self, p):
        if len(self.spelers) < 2 or self.niveau < 3:
            return False
        mijn = self.sterren(p)
        return all(self.sterren(q) > mijn for q in self.spelers if q is not p)

    def tol(self, i):
        v = self.vakjes[i]
        e = eiland_van(i)
        t = EILANDEN[e][1] * (1, 2, 3)[v['niveau']]
        if self.eilandheer(e) == v['eigenaar']:
            t *= 2
        return t

    def missie_gehaald(self, p, mid):
        eigen = [i for i, v in enumerate(self.vakjes) if v['eigenaar'] == p['pid']]
        if mid == 'vulkaan2':
            return sum(1 for i in eigen if eiland_van(i) == 'Vulkaaneiland') >= 2
        if mid == 'ijs2':
            return sum(1 for i in eigen if eiland_van(i) == 'IJseiland') >= 2
        if mid == 'slagen2':
            return p['slagen'] >= 2
        if mid == 'fort':
            return any(self.vakjes[i]['niveau'] == 2 for i in eigen)
        if mid == 'rijk':
            return p['goud'] >= 500
        if mid == 'palm2':
            return sum(1 for i in eigen if eiland_van(i) == 'Palmeiland') >= 2
        if mid == 'spook2':
            return sum(1 for i in eigen if eiland_van(i) == 'Spookeiland') >= 2
        if mid == 'schat2':
            return p['kisten'] >= 2
        if mid == 'bem6':
            return p['bemanning'] >= 6
        if mid == 'vier':
            return len(eigen) >= 4
        if mid == 'bouw2':
            return sum(1 for i in eigen if self.vakjes[i]['niveau'] >= 1) >= 2
        if mid == 'haven1':
            return any(self.vakjes[i]['niveau'] >= 1 for i in eigen)
        if mid == 'drie':
            return len({eiland_van(i) for i in eigen}) >= 3
        if mid == 'haven3':
            return p['langs'] >= 3
        return False

    def check_missies(self):
        for p in self.spelers:
            for m in p['missies']:
                if not m['klaar'] and self.missie_gehaald(p, m['id']):
                    m['klaar'] = True
                    self.ev('missie', pid=p['pid'], tekst=m['tekst'])

    # ---------- acties ----------
    def actie(self, pid, d):
        soort = d.get('type')
        if soort == 'tvklaar':
            # De tv heeft alles laten zien en uitgelezen: dan hoeft niemand langer te wachten
            # dan nodig. (Zonder tv blijft de geschatte wachttijd gewoon staan.)
            if int(d.get('seq') or 0) >= self.seq and self.bezig_tot > time.time() + 0.3:
                self.bezig_tot = time.time() + 0.3
                if self.slag and self.slag.get('tot'):
                    self.zet_wekker()
            return
        p = self.speler(pid)
        if soort == 'meedoen':
            return self.meedoen(pid, d)
        if p is None:
            raise Fout('Je doet nog niet mee.')
        if soort == 'weg':
            if self.fase != 'lobby':
                raise Fout('Het spel is al begonnen.')
            self.spelers.remove(p)
            self.melding(f"{p['naam']} stapt uit de lobby.")
            return
        if soort == 'start':
            return self.start(p, d)
        if soort == 'stoppen':
            # spelleider stopt het spel nu; er komt meteen een uitslag (zonder kraken)
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler kan het spel stoppen.')
            if self.fase in ('lobby', 'einde'):
                raise Fout('Er loopt nu geen spel.')
            self.slag = None
            self.keuze = None
            self.kraken = None
            self.ev('tekst', duur=0, tekst=f"{p['naam']} stopt het spel.")
            return self.eindtelling()
        if soort == 'opnieuw':
            # spelleider gaat terug naar de lobby: zelfde kapiteins, nieuw spel
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler kan opnieuw beginnen.')
            if self.fase == 'lobby':
                raise Fout('Jullie staan al in de lobby.')
            self.slag = None
            self.nieuw_spel(self.spelers)
            self.ev('tekst', tekst='Nieuw spel')
            return
        if soort == 'kraken':
            return self.kraken_inzet(p, d)
        if soort == 'krakenverder':
            if self.fase != 'kraken' or self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler kan dit.')
            return self.kraken_uitslag()
        if soort == 'geluid':
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler regelt het geluid.')
            for k in ('muziek', 'effecten'):
                if k in d:
                    self.geluid[k] = bool(d[k])
            return
        if soort == 'bord':
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler kiest het bord.')
            if self.fase != 'lobby':
                raise Fout('Het bord kies je voor het spel begint.')
            if d.get('bord') not in ('tafel', 'zee'):
                raise Fout('Dat bord bestaat niet.')
            self.bord = d['bord']
            return
        if soort == 'niveau':
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler kiest het niveau.')
            if self.fase != 'lobby':
                raise Fout('Het niveau kies je voor het spel begint.')
            n = int(d.get('niveau', 3))
            if n not in NIVEAUS:
                raise Fout('Dat niveau bestaat niet.')
            self.niveau = n
            if self.regels is not None:
                self.regels = min(self.regels, REGELS_PAGINAS[n] - 1)
            return
        if soort == 'regels':
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler zet de spelregels op de tv.')
            pg = d.get('pagina')
            self.regels = None if pg is None else max(0, min(REGELS_PAGINAS[self.niveau] - 1, int(pg)))
            return
        if soort == 'verleng':
            if self.spelers[0] is not p:
                raise Fout('Alleen de eerste speler kan het spel verlengen.')
            if self.fase not in ('gooien', 'keuze'):
                raise Fout('Verlengen kan alleen tijdens het spel.')
            if self.rondes >= RONDES_MAX:
                raise Fout(f'Langer dan {RONDES_MAX} rondes kan niet.')
            self.rondes = min(RONDES_MAX, self.rondes + 5)
            self.melding(f'Het spel duurt nu {self.rondes} rondes.')
            self.ev('tekst', duur=0, tekst=self.tekst)
            return
        if soort == 'plek':
            return self.kies_plek(p, d.get('keuze'))
        if soort == 'slaggooi':
            return self.slag_gooi(p)
        # beurt-acties
        if self.aan_de_beurt() is not p:
            raise Fout('Je bent niet aan de beurt.')
        if time.time() < self.bezig_tot - 0.25:
            raise Fout('Even wachten, kijk naar de tv.')
        if soort == 'gooi':
            return self.gooi(p, d.get('wind'))
        if soort == 'kies':
            return self.kies(p, d.get('id'))
        if soort == 'leg_mijn':
            return self.leg_mijn(p, d.get('vakje'))
        raise Fout('Onbekende actie.')

    def meedoen(self, pid, d):
        naam = str(d.get('naam', '')).strip()[:14]
        kleur = d.get('kleur')
        if not naam:
            raise Fout('Vul je naam in.')
        if kleur not in KLEUREN:
            raise Fout('Kies een kleur.')
        p = self.speler(pid)
        if any(q['kleur'] == kleur and q is not p for q in self.spelers):
            raise Fout('Die kleur is al gekozen.')
        if p:
            p['naam'] = naam
            p['kleur'] = kleur
            return
        if self.fase != 'lobby':
            raise Fout('Het spel is al begonnen. Wacht tot het volgende spel.')
        if len(self.spelers) >= MAX_SPELERS:
            raise Fout(f'Er doen al {MAX_SPELERS} kapiteins mee.')
        p = {'pid': pid, 'naam': naam, 'kleur': kleur}
        self.reset_speler(p)
        self.spelers.append(p)
        self.melding(f'{naam} doet mee!')

    def start(self, p, d):
        if self.fase != 'lobby':
            raise Fout('Het spel is al begonnen.')
        if self.spelers[0] is not p:
            raise Fout('De eerste speler start het spel.')
        if len(self.spelers) < 2:
            raise Fout('Je hebt minstens 2 kapiteins nodig.')
        r = int(d.get('rondes', 20))
        self.rondes = r if r in RONDES_KEUZE else 20
        missies = random.sample(MISSIES, 2 * len(self.spelers))
        for k, q in enumerate(self.spelers):
            self.reset_speler(q)
            if self.niveau >= 2:
                q['missies'] = [{'id': a, 'tekst': b, 'klaar': False} for a, b in missies[2 * k:2 * k + 2]]
        self.ronde = 1
        # Beginworp: iedereen gooit, de hoogste begint. Bij gelijk gooien alleen de hoogsten opnieuw.
        kand, worpen = list(self.spelers), []
        while len(kand) > 1 and len(worpen) < 8:
            w = {q['pid']: random.randint(1, 6) for q in kand}
            worpen.append(w)
            hoog = max(w.values())
            kand = [q for q in kand if w[q['pid']] == hoog]
        eerste = kand[0] if len(kand) == 1 else random.choice(kand)
        self.start_beurt = self.beurt = self.spelers.index(eerste)
        self.fase = 'gooien'
        self.ev('beginworp', duur=2500 + sum(900 * len(w) + 1500 for w in worpen), worpen=worpen, winnaar=eerste['pid'])
        self.ev('beurt', pid=eerste['pid'], ronde=1)
        self.melding(f"Niveau {NIVEAUS[self.niveau]}. {eerste['naam']} gooide het hoogst en mag beginnen!")

    def gooi(self, p, wind):
        if self.fase != 'gooien':
            raise Fout('Je kunt nu niet gooien.')
        if wind is not None:
            if 'wind' not in p['kaarten'] or int(wind) not in range(1, 7):
                raise Fout('Je hebt geen Gunstige wind.')
            p['kaarten'].remove('wind')
            n = int(wind)
            self.ev('worp', pid=p['pid'], n=n, wind=True)
            return self.beweeg(p, n)
        n = random.randint(1, 6)
        self.worp = n
        self.ev('worp', pid=p['pid'], n=n)
        if self.is_laatste(p) and not p['herworp']:
            self.fase = 'keuze'
            self.keuze = {'soort': 'herworp', 'tekst': f'Je gooit {n}. Jij mag nog één keer gooien.',
                          'opties': [{'id': 'vaar', 'label': f'Varen met {n}'}, {'id': 'opnieuw', 'label': 'Opnieuw gooien'}]}
            self.melding(f"{p['naam']} gooit {n}…")
            return
        self.beweeg(p, n)

    def beweeg(self, p, n):
        van = p['pos']
        langs = False
        for k in range(1, n + 1):
            if (van + k) % NT == 0:
                langs = True
        p['pos'] = (van + n) % NT
        self.ev('beweeg', duur=n * DUUR['stap'] + 400, pid=p['pid'], van=van, stappen=n)
        if langs:
            p['langs'] += 1
            if p['pos'] != 0:  # precies erop landen: dan krijg je alles in één keer bij het landen
                p['goud'] += HAVEN_GOUD
                self.ev('goud', pid=p['pid'], bedrag=HAVEN_GOUD, vakje=0)
        self.land(p)

    def land(self, p):
        i = p['pos']
        soort = SPECIAAL.get(i)
        naam = p['naam']
        if soort == 'haven':
            p['goud'] += 2 * HAVEN_GOUD
            self.ev('goud', pid=p['pid'], bedrag=2 * HAVEN_GOUD, vakje=0, precies=True)
            self.melding(f'{naam} landt precies in de Thuishaven: +{2 * HAVEN_GOUD} goud!')
            return self.einde_beurt()
        if soort == 'schat':
            return self.trek_kaart(p)
        if soort == 'storm':
            if self.niveau < 2:
                return self.kies_storm(p, 'goud')
            if p['bemanning'] > 1 and p['goud'] >= 40:
                return self.vraag(p, 'storm', 'Storm! Wat kies je?',
                                  [('goud', 'Betaal 40 goud'), ('man', 'Verlies 1 bemanningslid')])
            if p['bemanning'] > 1:
                return self.kies_storm(p, 'man')
            return self.kies_storm(p, 'goud')
        if soort == 'markt':
            opties = []
            if self.niveau < 2 and p['goud'] >= 40:
                opties.append(('wind', 'Gunstige wind (40)'))
            if self.niveau >= 2 and p['goud'] >= 30 and p['bemanning'] < MAX_BEMANNING:
                opties.append(('m1', '1 matroos (30)'))
            if self.niveau >= 2 and p['goud'] >= 60 and p['bemanning'] < MAX_BEMANNING - 1:
                opties.append(('m2', '2 matrozen (60)'))
            if p['goud'] >= MIJN_PRIJS and self.niveau >= 3:
                opties.append(('mijn', f'Zeemijn ({MIJN_PRIJS})'))
            opties.append(('niets', 'Niets kopen'))
            return self.vraag(p, 'markt', 'Welkom op de markt!', opties)
        v = self.vakjes[i]
        eiland = eiland_van(i)
        prijs, basistol = EILANDEN[eiland]
        if i in self.mijnen and self.mijnen[i] != p['pid']:
            legger = self.speler(self.mijnen.pop(i))
            goud = min(30, p['goud'])
            man = 1 if p['bemanning'] > 0 else 0
            p['goud'] -= goud
            p['bemanning'] -= man
            self.ev('mijn', pid=p['pid'], vakje=i, legger=legger['pid'] if legger else None, goud=goud, man=man)
            self.melding(f"BOEM! {naam} vaart op een zeemijn{' van ' + legger['naam'] if legger else ''}.")
        if v['eigenaar'] is None:
            if p['goud'] >= prijs:
                return self.vraag(p, 'kopen', f'Vrij water bij {eiland}.',
                                  [('koop', f'Kopen ({prijs} goud)'), ('niets', 'Doorvaren')])
            self.info(p, f'{naam} heeft te weinig goud om hier te kopen ({prijs} nodig, {p["goud"]} in kas). Doorvaren!')
            return self.einde_beurt()
        if v['eigenaar'] == p['pid']:
            if v['niveau'] < 2 and self.niveau >= 2:
                kosten = prijs // 2 if v['niveau'] == 0 else prijs
                wat = 'een haven' if v['niveau'] == 0 else 'een fort'
                if p['goud'] >= kosten:
                    return self.vraag(p, 'bouwen', f'Je eigen water bij {eiland}.',
                                      [('bouw', f'Bouw {wat} ({kosten})'), ('niets', 'Niets doen')])
            if self.niveau >= 2 and v['niveau'] < 2:
                self.info(p, f"{naam} heeft te weinig goud om hier te bouwen ({kosten} nodig). Doorvaren!")
            else:
                self.info(p, f'{naam} vaart door eigen water.', duur=1600)
            return self.einde_beurt()
        eigenaar = self.speler(v['eigenaar'])
        t = self.tol(i)
        opties = [('tol', f'Betaal {t} tol')]
        reden = ''
        if self.niveau >= 2:  # vanaf Stuurman mag je altijd aanvallen
            opties.append(('aanval', 'Val aan!'))
        return self.vraag(p, 'vijand', f"Water van {eigenaar['naam']} bij {eiland}.{reden}", opties)

    def vraag(self, p, soort, tekst, opties):
        self.fase = 'keuze'
        self.keuze = {'soort': soort, 'tekst': tekst, 'opties': [{'id': a, 'label': b} for a, b in opties]}
        self.melding(f"{p['naam']}: {tekst}")

    def kies(self, p, oid):
        if self.fase != 'keuze' or not self.keuze:
            raise Fout('Er is nu niets te kiezen.')
        if oid not in [o['id'] for o in self.keuze['opties']]:
            raise Fout('Die keuze bestaat niet.')
        soort = self.keuze['soort']
        self.keuze = None
        self.fase = 'gooien'
        i = p['pos']
        if soort == 'herworp':
            p['herworp'] = True
            if oid == 'opnieuw':
                n = random.randint(1, 6)
                self.ev('worp', pid=p['pid'], n=n)
                return self.beweeg(p, n)
            return self.beweeg(p, self.worp)
        if soort == 'storm':
            return self.kies_storm(p, oid)
        if soort == 'buit':
            return self.kies_buit(p, oid)
        if soort == 'markt':
            if oid == 'm1':
                p['goud'] -= 30
                p['bemanning'] += 1
                t = 'huurt 1 matroos'
            elif oid == 'm2':
                p['goud'] -= 60
                p['bemanning'] += 2
                t = 'huurt 2 matrozen'
            elif oid == 'wind':
                p['goud'] -= 40
                p['kaarten'].append('wind')
                t = 'koopt een Gunstige wind'
            elif oid == 'mijn':
                p['goud'] -= MIJN_PRIJS
                p['kaarten'].append('mijn')
                t = 'koopt iets geheims'
            else:
                t = 'kijkt rond op de markt'
            self.ev('markt', pid=p['pid'], tekst=t)
            self.melding(f"{p['naam']} {t}.")
            return self.einde_beurt()
        v = self.vakjes[i]
        prijs, basistol = EILANDEN[eiland_van(i)]
        if soort == 'kopen':
            if oid == 'koop':
                p['goud'] -= prijs
                v.update(eigenaar=p['pid'], niveau=0, geplunderd=None, schild=False)
                self.ev('koop', pid=p['pid'], vakje=i)
                self.melding(f"{p['naam']} koopt water bij {eiland_van(i)}.")
            else:
                self.melding(f"{p['naam']} vaart door.")
            return self.einde_beurt()
        if soort == 'bouwen':
            if oid == 'bouw':
                p['goud'] -= prijs // 2 if v['niveau'] == 0 else prijs
                v['niveau'] += 1
                self.ev('bouw', pid=p['pid'], vakje=i, niveau=v['niveau'])
                self.melding(f"{p['naam']} bouwt {'een haven' if v['niveau'] == 1 else 'een fort'}!")
            return self.einde_beurt()
        if soort == 'vijand':
            eigenaar = self.speler(v['eigenaar'])
            if oid == 'tol':
                self.betaal_tol(p, eigenaar, i)
                return self.einde_beurt()
            return self.start_slag(p, eigenaar, i)

    def kies_storm(self, p, oid):
        if oid == 'man':
            p['bemanning'] -= 1
            t = 'verliest 1 bemanningslid in de storm'
        else:
            b = min(40, p['goud'])
            p['goud'] -= b
            t = f'betaalt {b} goud aan de storm'
        self.ev('storm', pid=p['pid'], vakje=p['pos'], tekst=t)
        self.melding(f"{p['naam']} {t}.")
        return self.einde_beurt()

    def betaal_tol(self, p, q, i):
        t = self.tol(i)
        b = min(t, p['goud'])
        p['goud'] -= b
        q['goud'] += b
        tekort = b < t
        self.ev('tol', duur=2800 if tekort else None, van=p['pid'], naar=q['pid'], bedrag=b, vakje=i, tol=t, tekort=tekort)
        self.melding(f"{p['naam']} betaalt {b} tol aan {q['naam']}." + (f" Meer goud had {p['naam']} niet (de tol was {t})." if tekort else ''))

    def trek_kaart(self, p):
        p['kisten'] += 1
        mag = [k for k in KAARTEN if not (k[0] == 'matroos' and self.niveau < 2) and not (k[0] == 'mijn' and self.niveau < 3)]
        kid, naam, uitleg, _ = random.choices(mag, weights=[k[3] for k in mag])[0]
        if kid == 'munten':
            p['goud'] += 40
        elif kid == 'buit':
            p['goud'] += 70
        elif kid == 'matroos':
            p['bemanning'] = min(MAX_BEMANNING, p['bemanning'] + 1)
        elif kid == 'kaart':
            self.geef_bonus(p, 1, 'schatkaart')
        elif kid == 'lek':
            p['goud'] -= min(30, p['goud'])
        else:
            p['kaarten'].append(kid)
        self.ev('kaart', pid=p['pid'], vakje=p['pos'], kaart=kid, naam=naam, uitleg=uitleg)
        self.melding(f"{p['naam']} vindt in de schatkist: {naam} ({uitleg}).")
        return self.einde_beurt()

    def leg_mijn(self, p, vakje):
        if self.fase != 'gooien':
            raise Fout('Een mijn leg je aan het begin van je beurt.')
        if self.niveau < 3 or 'mijn' not in p['kaarten']:
            raise Fout('Je hebt geen zeemijn.')
        try:
            i = int(vakje)
        except (TypeError, ValueError):
            raise Fout('Kies een vakje.')
        if not (0 <= i < NT) or self.vakjes[i]['eigenaar'] != p['pid']:
            raise Fout('Een mijn mag alleen op je eigen water.')
        if i in self.mijnen:
            raise Fout('Daar ligt al een mijn.')
        p['kaarten'].remove('mijn')
        self.mijnen[i] = p['pid']  # geen gebeurtenis: niemand anders mag dit zien

    # ---------- zeeslag ----------
    # Stap 1 (alleen Kapitein): allebei in het geheim een plek kiezen.
    # Stap 2: aanvaller en verdediger gooien allebei zelf op de iPad of iPhone.
    def start_slag(self, p, q, i):
        self.slag_nr += 1
        raden = self.niveau >= 3
        self.slag = {'nr': self.slag_nr, 'a': p['pid'], 'd': q['pid'], 'vakje': i,
                     'stap': 'raden' if raden else 'gooien', 'keuze': {}, 'worp': {},
                     'raad': None if raden else ('d' if random.random() < 1 / 3 else None)}
        self.fase = 'zeeslag'
        self.ev('zeeslag', aanvaller=p['pid'], verdediger=q['pid'], vakje=i, raden=raden)
        if raden:
            self.melding(f"{p['naam']} valt {q['naam']} aan! Kies allebei in het geheim een plek.")
        else:
            if self.app(p) == self.app(q):
                self.melding(f"{p['naam']} valt {q['naam']} aan! Gooi allebei op je {self.app(p)}.")
            else:
                self.melding(f"{p['naam']} valt {q['naam']} aan! Gooi allebei: {p['naam']} op de {self.app(p)}, {q['naam']} op de {self.app(q)}.")
        self.zet_wekker()

    def zet_wekker(self):
        t = self.slag
        sec = RAAD_TIJD if t['stap'] == 'raden' else WORP_TIJD
        t['tot'] = max(time.time(), self.bezig_tot) + sec
        w = threading.Timer(t['tot'] - time.time() + 1.5, self.slag_tijd_op, args=(t['nr'], t['stap']))
        w.daemon = True
        w.start()

    def slag_speler(self, p):
        t = self.slag
        if self.fase != 'zeeslag' or not t:
            raise Fout('Er is nu geen zeeslag.')
        if p['pid'] not in (t['a'], t['d']):
            raise Fout('Jij vecht niet mee in deze zeeslag.')
        return t

    def kies_plek(self, p, keuze):
        t = self.slag_speler(p)
        if t['stap'] != 'raden':
            raise Fout('Er valt nu niets te kiezen.')
        if keuze not in PLEKKEN:
            raise Fout('Kies voorkant, midden of achterkant.')
        if p['pid'] in t['keuze']:
            raise Fout('Je hebt al gekozen.')
        t['keuze'][p['pid']] = keuze
        if len(t['keuze']) == 2:
            self.onthul_plek()

    def onthul_plek(self):
        t = self.slag
        ka, kd = t['keuze'][t['a']], t['keuze'][t['d']]
        t['raad'] = 'd' if ka == kd else 'a'
        t['stap'] = 'gooien'
        self.ev('raden', aanvaller=t['a'], verdediger=t['d'], a_plek=ka, d_plek=kd, winnaar=t['raad'])
        a, d = self.speler(t['a']), self.speler(t['d'])
        if t['raad'] == 'd':
            self.melding(f"{d['naam']} raadt goed: de aanval komt aan de {PLEKKEN[ka].lower()}! {d['naam']} krijgt +2. Gooi allebei!")
        else:
            self.melding(f"{a['naam']} valt aan de {PLEKKEN[ka].lower()} aan, {d['naam']} verdedigt de {PLEKKEN[kd].lower()}. Mis geraden, niemand krijgt iets. Gooi allebei!")
        self.zet_wekker()

    def slag_gooi(self, p):
        t = self.slag_speler(p)
        if t['stap'] != 'gooien':
            raise Fout('Eerst kiezen jullie een plek.')
        if p['pid'] in t['worp']:
            raise Fout('Je hebt al gegooid.')
        self.slag_worp(p)

    def slag_worp(self, p):
        t = self.slag
        n = random.randint(1, 6)
        t['worp'][p['pid']] = n
        self.ev('slagworp', pid=p['pid'], n=n)
        if len(t['worp']) == 2:
            self.slag = None
            self.fase = 'gooien'
            a, d = self.speler(t['a']), self.speler(t['d'])
            self.zeeslag(a, d, t['vakje'], t['worp'][t['a']], t['worp'][t['d']], t['raad'],
                         t['keuze'].get(t['a']), t['keuze'].get(t['d']))

    def slag_tijd_op(self, nr, stap):
        with self.lock:
            t = self.slag
            if not t or t['nr'] != nr or t['stap'] != stap:
                return
            if stap == 'raden':
                for pid in (t['a'], t['d']):
                    t['keuze'].setdefault(pid, random.choice(list(PLEKKEN)))
                self.onthul_plek()
            else:
                for pid in (t['a'], t['d']):
                    if self.slag and pid not in t['worp']:
                        self.slag_worp(self.speler(pid))
            self.verstuur()

    def zeeslag(self, p, q, i, a, d, raad=None, a_plek=None, d_plek=None):
        v = self.vakjes[i]
        basistol = EILANDEN[eiland_van(i)][1]
        was_koploper = self.niveau >= 3 and self.koploper() == q['pid']
        plus_a, plus_d = [], []  # (reden, punten) om op de tv te laten zien
        if p['bemanning'] > q['bemanning']:
            plus_a.append(('Meer bemanning', 1))
        elif q['bemanning'] > p['bemanning']:
            plus_d.append(('Meer bemanning', 1))
        if raad == 'd':
            plus_d.append(('Goed geraden' if self.niveau >= 3 else 'Op de goede plek', 2))
        # Eilandheer op een vakje zonder haven of fort: +1, maar niet bovenop de +2 van de goede plek (aanvaller ~24%)
        if self.eilandheer(eiland_van(i)) == q['pid'] and v['niveau'] == 0 and raad != 'd':
            plus_d.append(('Eilandheer', 1))
        ta = a + sum(n for _, n in plus_a)
        td = d + sum(n for _, n in plus_d)
        gevolgen = []
        buit = 0
        if ta > td:
            p['slagen'] += 1
            uitkomst = 'gewonnen'
            ander = {0: 'het vakje overnemen', 1: 'de haven kapot schieten', 2: 'het fort kapot schieten'}[v['niveau']]
            t = f"{p['naam']} wint de zeeslag! Kies op je {self.app(p)}: goud pakken of {ander}."
            gevolgen.append(f"{p['naam']} wint en mag kiezen: goud pakken of {ander}")
            if was_koploper:
                self.geef_bonus(p, 1, 'premie')
                t += ' Premie op de koploper: +1 ster!'
                gevolgen.append(f"{p['naam']} versloeg de koploper: +1 ster")
        else:
            overloper = p['bemanning'] >= 1
            p['bemanning'] = max(0, p['bemanning'] - 1)
            if overloper:  # het bemanningslid loopt over naar de winnaar
                q['bemanning'] = min(MAX_BEMANNING, q['bemanning'] + 1)
            uitkomst = 'verloren'
            b = min(2 * self.tol(i), p['goud'])  # verloren aanval: dubbele tol
            p['goud'] -= b
            q['goud'] += b
            buit = b
            if overloper:
                t = f"{q['naam']} slaat de aanval af! Een matroos van {p['naam']} gaat over naar {q['naam']}, en {p['naam']} betaalt dubbele tol: {b} goud."
                gevolgen.append(f"1 matroos van {p['naam']} gaat over naar {q['naam']}")
            else:
                t = f"{q['naam']} slaat de aanval af! {p['naam']} betaalt dubbele tol: {b} goud."
            gevolgen.append(f"{p['naam']} betaalt dubbele tol: {b} goud aan {q['naam']}")
            if ta == td:
                gevolgen.insert(0, 'Gelijk: de verdediger wint')
        self.ev('slag', duur=DUUR['slag'] + 1300 * len(gevolgen), aanvaller=p['pid'], verdediger=q['pid'], vakje=i,
                a=a, d=d, plus_a=plus_a, plus_d=plus_d, totaal_a=ta, totaal_d=td,
                a_plek=a_plek, d_plek=d_plek, uitkomst=uitkomst, buit=buit, gevolgen=gevolgen,
                premie=was_koploper and uitkomst != 'verloren', stand=self.sterstand())
        self.melding(t)
        if uitkomst == 'gewonnen':
            return self.vraag_buit(p, q, i)
        return self.einde_beurt()

    def vraag_buit(self, p, q, i):
        # De winnaar kiest: 2x de tol pakken, of het vakje overnemen door de prijs aan de eigenaar te betalen.
        prijs, basistol = EILANDEN[eiland_van(i)]
        goud = min(q['goud'], basistol * 2)
        self.buit = {'q': q['pid'], 'i': i, 'goud': goud, 'prijs': prijs}
        v = self.vakjes[i]
        opties = [('goud', f'Pak {goud} goud van {q["naam"]}')]
        if v['niveau']:
            # Staat er een haven of fort? Dan schiet je die eerst kapot; het vakje blijft (nog) van de ander.
            wat = 'het fort' if v['niveau'] == 2 else 'de haven'
            opties.append(('kapot', f'Schiet {wat} kapot' + (' (wordt een haven)' if v['niveau'] == 2 else '')))
            tekst = f"Je wint! Pak {goud} goud, of schiet {wat} van {q['naam']} kapot."
        else:
            if p['goud'] >= prijs:
                opties.append(('neem', f'Neem het vakje over voor {prijs} goud'))
            tekst = f"Je wint! Pak {goud} goud, of neem het vakje over door {prijs} goud aan {q['naam']} te betalen."
            if p['goud'] < prijs:
                tekst = f"Je wint! Pak {goud} goud. (Overnemen kost {prijs} goud, dat heb je niet.)"
        self.fase = 'keuze'
        self.keuze = {'soort': 'buit', 'tekst': tekst, 'opties': [{'id': a, 'label': b} for a, b in opties]}

    def kies_buit(self, p, oid):
        b, self.buit = self.buit, None
        q, i = self.speler(b['q']), b['i']
        v = self.vakjes[i]
        if oid == 'kapot' and v['niveau']:
            v['niveau'] -= 1
            self.ev('buit', pid=p['pid'], van=q['pid'], vakje=i, wat='kapot', niveau=v['niveau'], goud=0)
            self.melding(f"{p['naam']} schiet {'het fort van ' + q['naam'] + ' kapot: het is nu een haven' if v['niveau'] == 1 else 'de haven van ' + q['naam'] + ' kapot'}!")
        elif oid == 'neem' and v['niveau'] == 0 and p['goud'] >= b['prijs']:
            oud = v['niveau']
            p['goud'] -= b['prijs']
            q['goud'] += b['prijs']
            v.update(eigenaar=p['pid'], niveau=0, geplunderd=None, schild=False)
            self.mijnen.pop(i, None)
            self.ev('buit', pid=p['pid'], van=q['pid'], vakje=i, wat='neem', goud=b['prijs'])
            self.melding(f"{p['naam']} neemt het water van {q['naam']} over en betaalt {b['prijs']} goud.")
        else:
            g = min(q['goud'], b['goud'])
            q['goud'] -= g
            p['goud'] += g
            self.ev('buit', pid=p['pid'], van=q['pid'], vakje=i, wat='goud', goud=g)
            self.melding(f"{p['naam']} pakt {g} goud van {q['naam']}!")
        return self.einde_beurt()

    def einde_beurt(self):
        self.keuze = None
        self.check_missies()
        cur = self.spelers[self.beurt]
        for v in self.vakjes:
            if v['eigenaar'] == cur['pid']:
                v['schild'] = False
        self.beurt = (self.beurt + 1) % len(self.spelers)
        if self.beurt == self.start_beurt:  # iedereen is geweest: nieuwe ronde
            self.ronde += 1
            if self.ronde > self.rondes:
                if self.niveau < 2:
                    self.ronde = self.rondes
                    return self.eindtelling()
                return self.start_kraken()
            if (self.ronde - 1) % 10 == 0:
                self.tussenstand(self.ronde - 1)
        nxt = self.spelers[self.beurt]
        nxt['herworp'] = False
        self.fase = 'gooien'
        self.ev('beurt', pid=nxt['pid'], ronde=self.ronde)

    # ---------- finale ----------
    def start_kraken(self):
        self.ronde = self.rondes
        self.fase = 'kraken'
        # sterk genoeg dat je samen moet werken, maar altijd te verslaan (ongeveer 60% van alle bemanning)
        totaal = sum(q['bemanning'] for q in self.spelers)
        sterkte = max(2, round(totaal * 0.6) + random.choice((-1, 0, 1)))
        self.kraken = {'sterkte': sterkte, 'inzet': {}}
        self.ev('kraken', sterkte=sterkte)
        self.melding(f'De kraken komt! Kies op je {self.apps(self.spelers)} hoeveel bemanning je stuurt.')

    def kraken_inzet(self, p, d):
        if self.fase != 'kraken':
            raise Fout('De kraken is er nu niet.')
        n = int(d.get('aantal', 0))
        if n < 0 or n > p['bemanning']:
            raise Fout('Zoveel bemanning heb je niet.')
        self.kraken['inzet'][p['pid']] = n
        if len(self.kraken['inzet']) == len(self.spelers):
            self.kraken_uitslag()

    def kraken_uitslag(self):
        inzet = self.kraken['inzet']
        totaal = sum(inzet.values())
        gewonnen = totaal >= self.kraken['sterkte']
        if gewonnen:
            hoogste = max(inzet.values()) if inzet else 0
            for p in self.spelers:
                n = inzet.get(p['pid'], 0)
                if n >= 1:
                    self.geef_bonus(p, 1, 'kraken')
                if n == hoogste and n >= 1:
                    self.geef_bonus(p, 2, 'kraken')
        else:
            for p in self.spelers:
                p['goud'] -= min(50, p['goud'])
        # wie je stuurt, vecht en telt niet meer mee voor 'bemanning over'
        for p in self.spelers:
            p['bemanning'] -= inzet.get(p['pid'], 0)
        # de tv laat het gevecht zien: per kapitein die meedoet een aanval, daarna de afloop
        duur = 9000 + (1200 if any(not inzet.get(p['pid']) for p in self.spelers) else 0) + sum(3400 + 260 * min(n, 6) for n in inzet.values() if n > 0)
        self.ev('krakenuitslag', duur=duur, totaal=totaal, sterkte=self.kraken['sterkte'], gewonnen=gewonnen, inzet=inzet)
        self.eindtelling()

    def eindtelling(self):
        if self.niveau >= 2:
            for p in self.spelers:
                if p['bemanning'] >= 2:
                    self.geef_bonus(p, p['bemanning'] // 2, 'bemanning')
        rijkst = max(p['goud'] for p in self.spelers)
        for p in self.spelers:
            if p['goud'] == rijkst:
                self.geef_bonus(p, 2, 'rijkst')
        self.check_missies()
        rang = sorted(self.spelers, key=lambda p: (self.sterren(p), p['goud']), reverse=True)
        self.uitslag = [{'pid': p['pid'], 'sterren': self.sterren(p), 'goud': p['goud'], 'detail': self.detail(p)} for p in rang]
        self.fase = 'einde'
        rijen = self.rijen()
        self.ev('einde', duur=1700 * len(rijen) + 5000, winnaar=rang[0]['pid'],
                rijen=[{'id': k, 'naam': n} for k, n in rijen])
        self.melding(f"{rang[0]['naam']} wint Eilandkapers!")

    # ---------- staat ----------
    def staat(self, pid=None):
        cur = self.aan_de_beurt()
        s = {
            'fase': self.fase, 'ronde': self.ronde, 'rondes': self.rondes,
            'beurt': cur['pid'] if cur else None, 'tekst': self.tekst,
            'bezigTot': self.bezig_tot, 'geluid': self.geluid, 'regels': self.regels, 'regelsPaginas': REGELS_PAGINAS[self.niveau], 'niveau': self.niveau, 'bord': self.bord, 'versie': {'speler': versie('speler.html'), 'tv': versie('tv.html')}, 'niveauNaam': NIVEAUS[self.niveau], 'nu': time.time(), 'url': URL,
            'koploper': self.koploper() if self.fase != 'lobby' else None,
            'vakjes': self.vakjes,
            'spelers': [{
                'pid': p['pid'], 'naam': p['naam'], 'kleur': p['kleur'], 'goud': p['goud'],
                'bemanning': p['bemanning'], 'pos': p['pos'], 'sterren': self.sterren(p),
                'kaarten': len(p['kaarten']), 'missiesKlaar': sum(1 for m in p['missies'] if m['klaar']),
                'online': any(c['pid'] == p['pid'] for c in self.clients), 'apparaat': self.apparaat.get(p['pid']),
            } for p in self.spelers],
            'kraken': {'sterkte': self.kraken['sterkte'], 'klaar': list(self.kraken['inzet'].keys())} if self.kraken else None,
            'uitslag': self.uitslag, 'rijen': [{'id': k, 'naam': n} for k, n in self.rijen()],
            'keuzeTekst': self.keuze['tekst'] if self.keuze else None,
            'slag': {'aanvaller': self.slag['a'], 'verdediger': self.slag['d'], 'vakje': self.slag['vakje'],
                     'stap': self.slag['stap'], 'raad': self.slag['raad'], 'tot': self.slag.get('tot', 0),
                     'klaar': list(self.slag['keuze'] if self.slag['stap'] == 'raden' else self.slag['worp']),
                     'worp': self.slag['worp']} if self.slag else None,
            'speciaal': {str(k): v for k, v in SPECIAAL.items()},
        }
        p = self.speler(pid) if pid else None
        if p:
            s['ik'] = {
                'pid': p['pid'], 'missies': [{'tekst': m['tekst'], 'klaar': m['klaar']} for m in p['missies']],
                'kaarten': [{'id': k, 'naam': BEWAARKAARTEN.get(k, k)} for k in p['kaarten']],
                'keuze': self.keuze if cur is p else None,
                'herworpMag': self.is_laatste(p) and not p['herworp'],
                'host': self.spelers[0] is p,
                'mijnen': [i for i, o in self.mijnen.items() if o == p['pid']],
                'slagKeuze': self.slag['keuze'].get(p['pid']) if self.slag else None,
                'krakenInzet': self.kraken['inzet'].get(p['pid']) if self.kraken else None,
            }
        return s

    # In de lobby: wie de app sluit of de verbinding kwijt is, gaat na LOS_TIJD seconden uit de lobby.
    # Opent die kapitein het spel weer, dan stapt hij vanzelf opnieuw aan boord (speler.html).
    def ruim_lobby_op(self):
        if self.fase != 'lobby':
            return False
        nu = time.time()
        weg = []
        for p in self.spelers:
            if any(c['pid'] == p['pid'] for c in self.clients):
                p['los'] = None
            elif not p.get('los'):
                p['los'] = nu
            elif nu - p['los'] > LOS_TIJD:
                weg.append(p)
        for p in weg:
            self.spelers.remove(p)
            self.melding(f"{p['naam']} is niet meer verbonden en staat niet meer in de lobby.")
        return bool(weg)

    def verstuur(self):
        nieuw, self.nieuw = self.nieuw, []
        for c in list(self.clients):
            bericht = {'staat': self.staat(c['pid']), 'events': nieuw}
            c['q'].put(json.dumps(bericht))


SPEL = Spel()
IP = eigen_ip()
URL = f'http://{IP}:{POORT}/speler'


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=MAP, **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        if self.path.split('?')[0].endswith(('.html', '.js', '/tv', '/speler')):
            self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ('/', '/tv', '/tv.html'):
            return self.pagina('tv.html')
        if u.path in ('/speler', '/speler.html'):
            return self.pagina('speler.html')
        if u.path == '/stroom':
            return self.stroom(parse_qs(u.query))
        return super().do_GET()

    def pagina(self, naam):
        with open(os.path.join(MAP, naam), 'rb') as f:
            data = f.read().replace(b'__VERSIE__', versie(naam).encode())
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def stroom(self, q):
        pid = (q.get('pid') or [None])[0]
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'keep-alive')
        self.end_headers()
        c = {'q': queue.Queue(), 'pid': pid}
        app = (q.get('app') or [None])[0]
        with SPEL.lock:
            if pid and app in APPARATEN:
                SPEL.apparaat[pid] = app
            SPEL.clients.append(c)
            c['q'].put(json.dumps({'staat': SPEL.staat(pid), 'events': [], 'begin': True}))
            SPEL.verstuur()
        try:
            while True:
                try:
                    data = c['q'].get(timeout=5)
                    self.wfile.write(f'data: {data}\n\n'.encode())
                except queue.Empty:
                    self.wfile.write(b': ping\n\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with SPEL.lock:
                if c in SPEL.clients:
                    SPEL.clients.remove(c)
                SPEL.verstuur()

    def do_POST(self):
        if urlparse(self.path).path != '/actie':
            self.send_error(404)
            return
        lengte = int(self.headers.get('Content-Length', 0))
        try:
            d = json.loads(self.rfile.read(lengte) or b'{}')
        except ValueError:
            d = {}
        antwoord = {'ok': True}
        with SPEL.lock:
            try:
                SPEL.actie(str(d.get('pid', '')), d)
            except Fout as e:
                antwoord = {'ok': False, 'fout': str(e)}
            except (ValueError, TypeError, KeyError):
                antwoord = {'ok': False, 'fout': 'Er ging iets mis met deze actie.'}
            SPEL.verstuur()
        body = json.dumps(antwoord).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        # Een iPad of iPhone die in slaap valt of een pagina die herlaadt is geen fout.
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def start_opruimer():
    def loop():
        while True:
            time.sleep(3)
            with SPEL.lock:
                if SPEL.ruim_lobby_op():
                    SPEL.verstuur()
    threading.Thread(target=loop, daemon=True).start()


if __name__ == '__main__':
    start_opruimer()
    srv = Server(('0.0.0.0', POORT), Handler)
    print('Eilandkapers draait!')
    print(f'  Tv (op deze Mac):  http://localhost:{POORT}/tv')
    print(f'  Spelers (iPad of iPhone):    {URL}')
    print('Stoppen: Ctrl+C')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nTot de volgende keer, kapitein!')
