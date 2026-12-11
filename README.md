# Eilandkapers

Een zelfbedacht piratenbordspel voor 2 tot 4 spelers (vanaf ongeveer 9 jaar), een mix van kopen en tol innen, levenskeuzes en veroveren. Het bord staat op de tv via de Mac; elke speler speelt op een eigen iPad in Safari, allemaal via hetzelfde wifi-netwerk.

## Stand van zaken

- `ontwerp-3d.html`: speelbare 3D-ontwerpschets in de gekozen stijl (Speelgoed-3D), met het iPad-scherm ernaast.
- `ontwerp-3d-realistisch.html`: realistischere versie met spiegelend water, echte lucht, terreintexturen en gloed-effecten.
- `ontwerpen.html`: de vergelijking van de drie beeldstijlen (A, B, C) waaruit stijl A is gekozen.
- `lib/`: Three.js r128 met losse onderdelen (water, lucht, nabewerking). In `lib/Water.js` is de luchtspiegeling gehalveerd.
- `lib/tex/`: texturen van Poly Haven (CC0), zie `lib/tex/BRON.txt`.

## Lokaal bekijken

```bash
python3 -m http.server 8739
```

Open daarna http://localhost:8739/ontwerp-3d.html.

## Spelidee in het kort

- 12 rondes van ongeveer 40 tot 50 minuten; wie de meeste sterren heeft, wint.
- Niemand valt af; wie achterloopt, krijgt gunstige wind.
- Eerst plunderen, pas bij een tweede overwinning het eiland veroveren.
- Finale: de kraken valt aan en iedereen verdedigt samen.
