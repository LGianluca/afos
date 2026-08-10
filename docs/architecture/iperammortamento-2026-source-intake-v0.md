# Iperammortamento 2026 Source Intake v0

## Scopo

Questo contratto introduce il fondamento documentale del Rule Pack nazionale
`IT.NAT.IPERAMM2026` `0.1.0`, misura `LEGAL_BASELINE_2026-07-20`. Il pack è
`DRAFT / UNVALIDATED`, non contiene interpretazioni, regole o test vector e non è
pubblicabile né eseguibile.

`IT.NAT` è una nuova convenzione di giurisdizione nazionale italiana introdotta da
questo source intake. `LEGAL_BASELINE_2026-07-20` è una fotografia del corpus alla
data indicata e non è una versione definitiva della disciplina né un testo
consolidato.

Il perimetro è esclusivamente preparatorio alla futura pre-ammissibilità. Calcolo
quantitativo, classificazione tecnica definitiva, gestione post-accesso, decadenza e
recupero restano esclusi.

## Confine documentale

Il manifest registra sette fonti ufficiali distinte:

1. legge n. 199/2025, articolo 1, commi 427-436;
2. Allegato IV alla legge;
3. Allegato V alla legge;
4. articolo 7 del decreto-legge n. 38/2026 nel testo coordinato con la legge n. 88/2026;
5. decreto interministeriale 7 maggio 2026;
6. decreto direttoriale 10 giugno 2026;
7. decreto direttoriale 20 luglio 2026.

Ogni fonte ha URL HTTPS ufficiale diretto, identità e versione esplicite, data di
pubblicazione, timestamp di recupero con timezone e SHA-256 lowercase del byte stream
ufficiale acquisito. Per GU è stato hashato il corpo HTML ufficiale completo; per
MIMIT il PDF ufficiale integrale. Non sono stati hashati testo estratto, contenuto
normalizzato, screenshot o rendering. I byte sorgente non sono versionati nel
repository. Il validator resta offline, non scarica le fonti e non tenta di
riconciliare o aggiornare gli URL.

La legge n. 199/2025 nel corpus è il testo originario, non un testo consolidato. La
soppressione del vincolo di origine UE/SEE è rappresentata separatamente dalla fonte
successiva sull'articolo 7 del decreto-legge n. 38/2026 coordinato con la legge n.
88/2026.

Gli endpoint HTML ufficiali GU possono mutare i byte di risposta anche a parità di
contenuto giuridico. La stabilità osservata in due recuperi consecutivi è un'evidenza
puntuale, non una garanzia futura. La CI verifica offline i valori registrati e non può
ricalcolare i digest mediante download; poiché il corpus binario non è vendorizzato,
resta questo limite di riproducibilità byte-per-byte.

Il decreto direttoriale del 10 giugno conserva l'identità
`IT.NAT.IPERAMM2026.DD.2026-06-10`; la versione sorgente registra separatamente il
protocollo MIMIT `0043378` dell'11 giugno 2026.

## Fonti differite

Modelli, guide e istruzioni GSE possono entrare in una versione successiva soltanto
quando siano contemporaneamente:

- recuperati da URL ufficiale diretto e stabile;
- identificati per versione;
- verificati byte-per-byte;
- associati a SHA-256 lowercase.

In assenza anche di uno solo dei requisiti restano backlog e non possono essere
marcati `VERIFIED`. Lo stesso principio si applica a futuri decreti, circolari, FAQ o
provvedimenti di MIMIT, MEF, GSE e Agenzia delle entrate.

## Invarianti del pack source-only

- `interpretations`, `rule_files` e `test_vector_files` sono tuple vuote;
- non esistono directory `rules/` o `tests/` nel pack;
- la validazione draft produce zero compiled rule;
- l'unico warning atteso è `PUBLICATION_GATE_NOT_EVALUATED`;
- `publication_gate_evaluated`, `is_publishable` e `is_executable` sono falsi;
- il pack semantic SHA-256 lega identità, periodo e registry delle fonti;
- nessun test effettua accesso di rete;
- README e architecture note sono documentazione, non authority normativa;
- nessuna assenza documentale può essere trasformata in esito favorevole.

Il Draft Rule Pack Boundary esistente supporta tuple editoriali vuote; non è quindi
necessaria una modifica al loader, al Rule Engine o alla governance.

## Handoff

Una futura PR sulle interpretazioni dovrà fissare locatori, rationale, autore, reviewer
e decision record senza creare implicitamente regole. Soltanto una PR successiva potrà
proporre regole atomiche e test vector. Readiness, approval, release e registry restano
transizioni ulteriori e indipendenti.
