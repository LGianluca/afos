# ADR-003 — Formato editoriale dei Rule Pack

- Stato: Accepted
- Data: 2026-07-31

## Contesto

I file delle misure agevolative sono contenuto editoriale non fidato. Devono essere
leggibili da measure owner e reviewer, ma non possono diventare input del Rule Engine
senza un confine deterministico che ne verifichi struttura, provenienza e versione.

## Decisione

AFOS usa YAML come formato sorgente editoriale e JSON canonico UTF-8 soltanto come
rappresentazione semantica in memoria. Il Rule Engine continua a ricevere esclusivamente
modelli `Rule` strict e immutabili.

Il parser editoriale usa direttamente `PyYAML==6.0.3` e un loader derivato da
`SafeLoader`. Tag espliciti, costruttori Python, anchor, alias, merge key, duplicate key,
documenti multipli e timestamp impliciti sono vietati. Dimensione, numero di file,
profondità e numero di nodi sono limitati prima della costruzione dei DTO.
Una merge key YAML è riconosciuta dal contesto dei token: la chiave plain `<<` è
vietata, mentre la stessa sequenza quotata come chiave o valore resta una normale
stringa.

Il Draft Rule Pack Boundary v0 accetta come compilabili soltanto manifest e regole
`DRAFT / UNVALIDATED`. Un `CompiledEditorialRule` conserva il `Rule` non eseguibile e
la catena fonte → interpretazione → regola, ma non rappresenta un pack pubblicato.
Se la validazione produce anche un solo errore, non restituisce regole compilate né il
semantic hash del pack.

Ogni artifact conserva due identità distinte:

- source SHA-256 sui byte originali;
- semantic SHA-256 sul JSON canonico della proiezione validata.

Il publication gate, le transizioni editoriali, il contenuto dei test vector, gli
approval hash e gli artifact eseguibili sono rinviati a un incremento successivo.

## Conseguenze

- YAML resta ergonomico senza essere un formato direttamente eseguibile;
- le coercizioni YAML non entrano nel contratto del Rule Engine;
- fonti e interpretazioni sono tracciate e versionate prima della pubblicazione;
- nessun file DRAFT può aggirare il futuro publication gate;
- il parser YAML è una dipendenza diretta, pinning necessario in assenza di lock Python.
- ogni API pubblica del loader valida autonomamente root, confinement e reparse point;
- la canonicalizzazione rifiuta float, mapping key non stringa e datetime senza timezone;
- la catena normativa richiede almeno una fonte per interpretazione e regola;
- il report applica un limite deterministico al numero di issue.
