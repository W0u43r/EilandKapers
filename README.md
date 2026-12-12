# Eilandkapers

Een zelfbedacht piratenbordspel voor 2 tot 4 spelers (vanaf ongeveer 9 jaar), een mix van kopen en tol innen, levenskeuzes en veroveren. Het bord staat op de tv via de Mac; elke speler speelt op een eigen iPad of iPhone in Safari, allemaal via hetzelfde wifi-netwerk.

## Spelen

### Snelste manier: de Mac-app

Dubbelklik op **Eilandkapers.app** in deze map. De app start de server en toont het bord in een eigen venster op volledig scherm, met geluid. Sluit het spel met **Cmd+Q**; dan stopt de server ook. Herladen kan met **Cmd+R**. Zolang de app open is, gaat het scherm niet op zwart. Klik met de rechtermuisknop op het icoon in het Dock en kies **Opties → Houd in Dock** om hem daar te bewaren. Laat de app wel in deze map staan, want hij zoekt `server.py` ernaast. Het logboek staat in `~/Library/Logs/Eilandkapers.log`.

De app is gemaakt in Swift (`mac-app/main.swift`). Opnieuw bouwen: `mac-app/bouw.sh`.

Op de iPads (een iPhone kan ook, staand of liggend): open het spelersadres in Safari en kies **Deel → Zet op beginscherm**. Dan krijg je een Eilandkapers-icoon dat het spel over het hele scherm opent. De balk met klok en batterij kan een webpagina niet weghalen; het spel kleurt hem mee, zodat hij opgaat in de pagina.

#### Bord op de tv met AirPlay

Kies in de app **Beeld > AirPlay naar tv…** (Shift+Cmd+A). Dat opent de beeldscherminstellingen van de Mac; kies daar je Apple TV of AirPlay-tv en zet hem op *Gebruik als apart beeldscherm*. Kies daarna **Beeld > Zet het bord op het andere scherm** (Shift+Cmd+T): het bord springt naar de tv en gaat daar volledig scherm. Een app kan AirPlay zelf niet aanzetten; dat blijft één keer kiezen in de instellingen of via het Bedieningspaneel > Scherm-synchronisatie.

Hapert het bord (bijvoorbeeld via AirPlay)? Het meet zelf hoe vloeiend het loopt en schakelt dan een stand lichter: Mooi, Normaal, Snel of Heel snel. Rechtsonder zie je kort welke stand het kiest. Met de toets **Q** kies je zelf een stand; druk zo vaak tot er weer *automatisch* staat.

Voor AirPlay helpt het ook om in de beeldscherminstellingen bij de Apple TV de resolutie op **1080p** te zetten in plaats van 4K.

## Geluid

Het bord maakt zelf geluid: zee-geruis, vijf eigen deuntjes die elkaar afwisselen (zeemanslied, hoornpijp, wals, schattenjacht en mars) en effecten voor de dobbelsteen, munten, kanonnen, storm en de kraken. Alles wordt in de browser gemaakt, er zijn geen geluidsbestanden. De eerste speler (spelleider) zet muziek en effecten aan of uit op de eigen iPad of iPhone. De knop linksboven op de tv schakelt tussen alles aan, alleen effecten en uit. Met de toetsen **M** (geluid) en **N** (muziek) kan het ook. Open je het bord in een gewone browser in plaats van de app, dan moet je eerst één keer klikken voordat de browser geluid toelaat.

### Met de hand

Je hebt alleen Python 3 nodig (staat al op de Mac), geen extra pakketten.

1. Start de server op de Mac:

   ```bash
   python3 server.py
   ```

   Vraagt macOS of Python inkomende verbindingen mag accepteren, kies dan **Sta toe**. Anders kunnen de iPads en iPhones de Mac niet bereiken.
2. Open op de Mac http://localhost:8739/tv en zet dat venster op de tv (volledig scherm: Ctrl+Cmd+F).
3. Elke speler scant met de iPad of iPhone de QR-code op de tv, of typt het adres dat eronder staat. De iPads en iPhones moeten op hetzelfde wifi-netwerk zitten.
4. Iedereen kiest een naam en een van de 5 kleuren (rood, blauw, groen, geel, zwart). De eerste speler is de spelleider: die kiest het niveau (Scheepsmaatje, Stuurman of Kapitein), het bord (speelbord op tafel of eilanden op zee) en hoe lang jullie spelen, start het spel, regelt het geluid op de tv kan de spelregels op de tv laten zien en kan het spel stoppen of opnieuw beginnen.

De spelregels staan in [spelregels.md](spelregels.md). Stoppen doe je met Ctrl+C in het venster van de server.

## Bestanden

- `server.py`: de spelserver. Bewaakt de spelregels, houdt de stand bij en stuurt elke verandering live naar de tv en de iPads en iPhones.
- `tv.html`: het bord op de tv, de realistische 3D-versie.
- `speler.html`: het scherm op de iPad of iPhone van elke speler.
- `spelregels.md`: de volledige spelregels.
- `Eilandkapers.app`: Mac-app die de server start en het bord op volledig scherm toont; bron in `mac-app/`.
- `icoon/`: het piratenicoon (SVG-bron en PNG's) en de app-instellingen voor het beginscherm (`manifest-*.json`).
- `ontwerp-3d.html`, `ontwerp-3d-realistisch.html`, `ontwerpen.html`: de eerdere ontwerpschetsen.
- `lib/`: Three.js r128 met losse onderdelen (water, lucht, nabewerking) en een QR-code-bibliotheek (MIT). In `lib/Water.js` is de luchtspiegeling gehalveerd.
- `lib/tex/`: texturen van Poly Haven (CC0), zie `lib/tex/BRON.txt`.

Testen met meerdere spelers op één computer kan door achter het spelersadres een eigen achtervoegsel te zetten, zoals `/speler#a` en `/speler#b`.

## Spelidee in het kort

- 12, 20, 30 of 40 rondes, en de spelleider kan tijdens het spel verlengen. Wie de meeste sterren heeft, wint.
- Niemand valt af; wie de minste sterren heeft, mag elke beurt één keer opnieuw gooien.
- Wie een zeeslag wint, kiest: goud pakken of het vakje overnemen (en betalen). Staat er een haven of fort, dan schiet je dat eerst kapot. Verlies je, dan betaal je dubbele tol.
- Geheim op je iPad of iPhone: je 2 missies, je kaarten, waar je in de zeeslag aanvalt of verdedigt (voorkant, midden, achterkant) en waar je zeemijnen liggen.
- In de zeeslag gooien aanvaller en verdediger allebei zelf op hun iPad of iPhone.
- Finale: de kraken valt aan en iedereen verdedigt samen.
