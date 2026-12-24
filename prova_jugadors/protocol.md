# Prova pilot amb jugadors: protocol

**Objectiu.** Comprovar, amb 3–5 jugadors, si l'informe de partida s'entén i és útil, i trobar els
problemes abans de l'estudi amb més participants (10–20). La prova no mesura si l'agent guanya:
mesura l'informe.

**Què cal tenir abans de començar**

- La resposta del tutor sobre el consentiment informat (si n'hi ha prou amb el full de
  [consentiment.md](consentiment.md) o cal un altre tràmit). Sense això, no es comença.
- 3–5 participants majors d'edat que juguin a Pokémon competitiu (BSS, VGC o Smogon), amb
  experiència variada. Millor si no tenen cap relació de dependència amb l'investigador.
- Per jugar des de fora: `cloudflared` instal·lat (`winget install --id Cloudflare.cloudflared`).

## Preparació (el dia de la prova)

1. Obrir `4_prova_amb_jugadors.bat`. Engega els servidors amb una clau d'invitació nova, el túnel i
   els dos agents, i escriu l'**enllaç d'invitació** (també a `informes/web/convidacio.txt`).
   Sense túnel, només per a la mateixa xarxa: `4_prova_amb_jugadors.bat --lan`.
2. Provar l'enllaç des del mòbil amb dades mòbils (fora de la xarxa de casa) abans d'enviar-lo.
3. Decidir amb cada participant si juga a individuals (BSS) o a dobles (VGC): el format que ja juga.
4. Enviar a cada participant, en privat: l'enllaç d'invitació, el full de consentiment i aquestes
   tres línies d'instruccions (també surten a la portada del client):
   - obre l'enllaç i clica «Juga a individuals» o «Juga a dobles (VGC)»: la partida comença sola, amb un
     nom provisional i un equip a l'atzar;
   - si vols triar l'equip, obre la pàgina d'equips de prova i clica «Juga amb aquest equip»; per jugar
     amb un de teu, segueix «Jugar amb un equip teu» a la portada;
   - si et canvies el nom, que no sigui el teu nom real ni el teu usuari d'altres llocs.
5. Assignar a cada participant un codi (P1, P2...) i apuntar quin nom li ha sortit (es manté encara que
   tanqui la pàgina, si torna amb el mateix navegador). Aquesta
   correspondència es guarda a part (`prova_jugadors/respostes/`, que no es puja a GitHub).

L'adreça del túnel canvia cada vegada que s'engega: si cal tornar-lo a engegar, cal tornar a
enviar l'enllaç.

## La sessió (30–40 minuts per participant)

Millor per videotrucada amb pantalla compartida, o presencial. No es grava ni àudio ni vídeo:
només es prenen notes.

| Pas | Què es fa | Temps |
|---|---|---|
| 1 | Llegir el full de consentiment, resoldre dubtes i acceptar-lo | 5 min |
| 2 | Entrar amb l'enllaç i, si vol, triar l'equip o carregar el seu | 5 min |
| 3 | Partida 1 contra l'agent (`TFGAgent` o `TFGAgentVGC`) | 5–10 min |
| 4 | Obrir l'informe (l'enllaç és al xat del combat) i llegir-lo **pensant en veu alta**: què entén, què no, què li sorprèn. No l'ajudo, només prenc notes | 5 min |
| 5 | Preguntes curtes sobre aquest informe (part B del qüestionari) | 3 min |
| 6 | Partida 2 (i 3 si hi ha temps), amb els passos 4 i 5 | 10–15 min |
| 7 | Qüestionari final: parts A, C, D i E de [questionari.md](questionari.md) | 10 min |
| 8 | Entrevista curta: què li ha estat més útil, què canviaria | 5 min |

**Durant la sessió no s'explica com funciona l'informe**, llevat que el participant es bloquegi
(i llavors s'apunta). El que no s'entén sol és precisament el que cal millorar.

## Què s'apunta

- Problemes tècnics o bloquejos: on, quan i com s'han resolt.
- Quant triga a entendre el gràfic de probabilitat i les marques (?!, ?, ??).
- Per a cada decisió marcada: si el participant hi està d'acord (sí / no / no ho sé) i per què.
- Explicacions que li semblen estranyes, incorrectes o difícils.
- Què mira primer de l'informe i què no mira.

## Dades i privadesa

- Es desen només en aquest ordinador: les partides (`replays/`), els equips i les tries que desa
  el servidor (`showdown/logs/tfg/`), els informes (`informes/web/`) i les respostes i notes
  (`prova_jugadors/respostes/`). Cap d'aquestes carpetes es puja a GitHub.
- El servidor web no desa adreces IP, i el servidor del joc no les veu (totes les connexions hi
  arriben des d'aquest ordinador). Amb el túnel, la connexió passa xifrada per Cloudflare.
- Per a la memòria, tot es pseudonimitza abans d'analitzar-ho: codis P1–P5 en lloc dels noms.
- Si un participant ho demana, s'esborren les seves dades: el seu nom a
  `informes/web/index.jsonl` diu quins informes i partides són seus.
- En acabar el TFG s'esborra tot.

## Problemes coneguts

- Si dos participants fan servir el mateix ordinador, cal canviar el nom (el botó de dalt a la dreta)
  entre l'un i l'altre: el navegador recorda l'últim.
- El client surt en l'idioma del navegador: les instruccions donen els noms dels botons en anglès
  i en castellà.
- Algunes imatges de megaevolucions de Champions no surten al client local (es veu una imatge
  trencada). No afecta el joc.
- L'informe tarda uns segons a estar a punt després de la partida. Si s'obre abans, la pàgina
  d'espera es recarrega sola.
- L'informe mira com a molt dos torns endavant: una jugada que es veu més tard pot semblar pitjor del
  que és. Si un participant ho comenta, és una dada valuosa: s'apunta.

## Criteris orientatius

No són un aprovat o suspès: serveixen per decidir què cal canviar abans de l'estudi gran.

- Cap problema tècnic que impedeixi jugar o obrir l'informe.
- Puntuació SUS de 68 o més (la mitjana habitual dels sistemes avaluats amb SUS).
- Mitjana de 4 o més sobre 5 a les preguntes de comprensió (C1–C3).
- La majoria de participants hi estan d'acord en la majoria de decisions marcades.

## Després de la prova

1. Passar les respostes a un full de càlcul amb el codi de participant (sense noms).
2. Calcular la puntuació SUS (instruccions al qüestionari) i les mitjanes de la resta.
3. Fer la llista de canvis, per ordre d'importància, i aplicar-los abans de l'estudi gran.
4. Explicar el resultat a la memòria (capítol d'avaluació), amb els límits: pocs participants,
   no és una mostra representativa.
