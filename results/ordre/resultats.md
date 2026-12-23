# Qui es mou primer: encert del supòsit de velocitat

Generat amb `python -m aprenentatge.validar_ordre`: 6000 partides de prova. Torns en què els dos actius fan un moviment de la mateixa prioritat (sense Quick Claw ni habilitats que canviïn la prioritat). Els dos amb el supòsit de l'estimador (32 punts i naturalesa favorable); un empat compta mig encert.

| Torns | Nombre | Encert |
|---|---|---|
| tots | 24498 | 87.8% |
| el supòsit dona empat | 1183 | 50.0% |
| velocitats suposades a menys d'un 10% | 4643 | 72.7% |
| velocitats suposades a més d'un 10% | 18672 | 93.9% |
| amb Trick Room | 331 | 92.6% |

Espècies que es mouen després quan el supòsit deia que anirien primer (vegades):

- Charizard-Mega-Y: 196
- Archaludon: 174
- Mimikyu-Busted: 140
- Garchomp: 123
- Metagross-Mega: 118
- Corviknight: 113
- Rotom-Wash: 101
- Dragonite-Mega: 70
- Salamence-Mega: 62
- Starmie-Mega: 58
- Floette-Mega: 50
- Staraptor-Mega: 43
- Lucario-Mega-Z: 43
- Volcarona: 32
- Baxcalibur: 31
