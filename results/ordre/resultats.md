# Qui es mou primer: encert del supòsit de velocitat

Generat amb `python -m aprenentatge.validar_ordre`: 6000 partides de prova. Torns en què els dos actius fan un moviment de la mateixa prioritat (sense Quick Claw ni habilitats que canviïn la prioritat). Els dos amb el supòsit de l'estimador (32 punts i naturalesa favorable); un empat compta mig encert.

| Torns | Nombre | Encert |
|---|---|---|
| tots | 24431 | 87.7% |
| el supòsit dona empat | 1105 | 50.0% |
| velocitats suposades a menys d'un 10% | 4613 | 72.9% |
| velocitats suposades a més d'un 10% | 18713 | 93.6% |
| amb Trick Room | 325 | 94.2% |

Espècies que es mouen després quan el supòsit deia que anirien primer (vegades):

- Charizard-Mega-Y: 196
- Archaludon: 175
- Mimikyu-Busted: 146
- Corviknight: 120
- Garchomp: 119
- Metagross-Mega: 118
- Rotom-Wash: 101
- Dragonite-Mega: 71
- Salamence-Mega: 63
- Starmie-Mega: 58
- Floette-Mega: 50
- Staraptor-Mega: 42
- Lucario-Mega-Z: 40
- Umbreon: 40
- Primarina: 38
