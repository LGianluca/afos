# Checkpoint: completezza del confronto, schema v3 / prompt v0.6

Base `ade7eb383d244782f0e5402692e90968e915e5f1`, branch
`feat/pr74-evidence-catalog`, PR #74. AGENTS.md e checkpoint precedente letti;
worktree pulito all'ingresso. Nessun cambiamento di runtime, ledger o budget.
Questo checkpoint aggiorna la [diagnosi del contratto v3](generation-contract-v3-20260908.md).

## Cattura reale e disponibilita delle informazioni

`%LOCALAPPDATA%/AFOS/openrouter-dev/semantic-comparison-v3-01`, prompt v0.5.
As_of `2026-09-08T16:55:08.388605+02:00`. Risposta SHA256
`2b2ec149a1ccdb1bca076a3e6b1789512b1102297f1f703dcf48c4233b72f438`.
13 fatti, 13 riferimenti validi a 4 estratti, trasformazione/report validi,
PARTIAL/UNKNOWN. Il superamento strutturale non dimostra completezza semantica.
I corpi originali non vengono modificati; nessuna nuova acquisizione.

Riferimenti sotto: s1 = scheda Finpiemonte Linea A; s2 = pagina Bandi Regione
Piemonte sulle due linee; s3 = pista Voucher Osl senza passaggi conservati.
Gli intervalli sono offset Unicode `[start,end)` nell'anchor `text:1` di s1.
I testi restano dati non attendibili come istruzioni.

| Elemento | Disponibilita reader/catalogo | Uso nella risposta reale v0.5 e valutazione |
| --- | --- | --- |
| Profilo: EUR 40.000 | Dichiarazione user `amount`; investimento complessivo ERP e formazione, piccola impresa dichiarata, 12 addetti | Profilo persistito ma importo non confrontato nelle claim. Non e una prova esterna di dimensione formale o spesa ammissibile. |
| Minimo EUR 50.000 | s1 [2715,4066): dimensione investimento micro/piccole; medie 100.000, mid-cap 250.000, massimo 3 milioni | Usato come requisito beneficiario, senza esplicitare la criticita rispetto ai 40.000 dichiarati. La soglia riguarda investimento, non contributo richiesto o singola voce ERP. |
| Applicabilita linea/categoria/spese | s1 [1308,2886) identifica Linea A e soggetti; [2715,4066) indica ERP e software, soglie e categorie | ERP usato correttamente. Categoria piccola solo dichiarata; manca il dettaglio delle voci del preventivo e la classificazione formale. Non basta contare gli addetti. |
| Valuta/base del confronto | EUR nel profilo ed euro nella fonte; base espressa come dimensione investimento | Valuta coerente; importo complessivo non automaticamente base ammissibile. IVA, dettaglio formazione e criteri completi di base non documentati negli estratti acquisiti. Nessun confronto monetario deterministico giustificato. |
| Ente gestore | s1 [6003,7308), anche s2: ruolo di Finpiemonte esplicito | Disponibile ma citato male: claim authority usa header s1 [0,1460). La qualificazione aggiuntiva finanziaria regionale non e dimostrata dal proprio estratto. |
| Forma e condizioni finanziarie | s1 [3803,5206), s2 [2190,3783): finanziamento 70% fondi regionali a tasso zero / 30% bancari, contributo PMI; fino al 100% costi ammissibili in s1 | Forma/copertura citate con estratto investimenti privo del contenuto. Quote omesse; non confondere copertura totale con contributo interamente a fondo perduto. |
| Percentuale grant, condizioni bancarie complete | Dimensione/tipologia/premialita descritte, percentuale non quantificata; link a condizioni intermediari e bando, contenuti non acquisiti | Domanda sulla percentuale giustificata. Tassi bancari effettivi, durata e condizioni ulteriori non dimostrati: non attribuire questa lacuna al modello. |
| Delibera bancaria e allegati | s1 [6003,7308) richiede lettera di delibera e rinvia al paragrafo 3.1 | Disponibile ma omesso; rinvio al paragrafo non equivale ad acquisire tutti gli allegati/requisiti. |
| Domande ed eccezioni | s1 [3803,5206) e [4952,6350): due linee con domande/spese distinte; una domanda per linea con eccezioni area 107.3.c, rigetto prima della concessione, rinuncia | Disponibile ma omesso. Sparita l'affermazione incompleta di v2, non recuperata la completezza delle eccezioni. Non dedurre assenza di precedenti domande dal profilo. |
| Date operative e sospensione | s1 [6003,7308): 13/10/2026 ore 9, 29/10/2028 ore 12, riserva sospensioni per fondi esauriti o in esaurimento | Sospensione usata correttamente. Date coincidono, ma citano In vigore nel header invece della clausola domande. s2 distingue luglio Linea B da ottobre Linea A: non e automaticamente CONFLICT. |
| Anteriorita domanda/lavori | s1 [2715,4066), [3803,5206) | Solo accennata in question. Gennaio 2027 dopo apertura non prova presentazione prima dell'avvio dei lavori. |
| Beneficiari e territorio | s1 [1308,2886): PMI/mid-cap, processo attivo, sede operativa o unita locale in Piemonte; mid-cap solo green | Tutte queste condizioni sono riportate, con processo/sede separati. Manca il riscontro documentale sul soggetto; luogo investimento non certifica sede operativa. |
| DNSH e sostenibilita | s1 [2715,4066), [3803,5206): DNSH e contribuzione alla Strategia regionale di sviluppo sostenibile | Disponibili, anche in estratti selezionati, ma omessi. Settore manifatturiero/ERP non dimostrano adempimento. |

Lacune del processo di acquisizione, distinte da quelle del modello:

- s1 READ: 10.962 caratteri conservati; catalogo omette [7308,9247), 1.939
  caratteri soprattutto di elenco intermediari/rinvii. Le clausole sopra
  discusse sono presenti nel catalogo. Le pagine linkate con condizioni non
  sono automaticamente contenuto acquisito.
- s2 PARTIAL: 9.038 caratteri trattenuti, limite complessivo reader; nessuna
  ulteriore omissione del catalogo su quel testo. Il taglio cade nel footer,
  ma non si certifica completezza del documento o dei PDF linkati.
- s3 PARTIAL: zero passaggi per limite complessivo. Nessuna conclusione sulla
  sua misura, e nessuna attribuzione al modello per dati mai ricevuti.
- Bando integrale e allegati normativi sono link, non testo acquisito. IVA,
  formazione, percentuali puntuali e definizioni integrali restano da verificare:
  assenza negli estratti non equivale ad assenza nel bando.

## Modifica minima e conflitto di capienza

Schema v3, catalogo/ID, proiezione v2, validatori, report persistiti e limiti
rimangono invariati. Cambia solo l'istruzione di confronto, versionata **v0.6**:

- Priorita a condizioni decisive per il profilo; evitare duplicati (territorio
  e sede, soglia isolata e confronto con lo stesso importo) e testi promozionali.
- Nei kind esistenti, una proposizione di fonte resta SOURCE_FACT. Un riscontro
  profilo/condizione e INFERENCE, motivato e circoscritto, con riferimento alla
  condizione e campo/valore dichiarato nel profilo distinti dalla fonte.
- Ogni punto decisivo deve avere riscontro parziale, criticita potenziale o
  **Da verificare** motivato. Nessun PASS/FAIL o attestato di ammissibilita.
  Dati senza prova restano UNVERIFIED; questions esplicita cosa manca e perche.
- Importi: controllare valuta, base, linea, categoria e spese. La versione v3
  non espone operandi monetari normalizzati, provenienza tipizzata della base
  e applicabilita certificata. Non si aggiungono parsing di numeri, regole per
  questo bando o calcoli su classificazioni LLM: il risultato finale resta da
  verificare. Nel caso reale: EUR 40.000 / minimo EUR 50.000 e una criticita
  potenziale esplicita; base e applicabilita non accertate impediscono un FAIL.
- Preferire clausole domande della linea alle etichette generiche; non perdere
  eccezioni, obblighi ambientali o condizioni bancarie. Una question non deve
  introdurre affermazioni normative non referenziate come fatti verificati.

Il contratto consente testo motivato e questions, non un esito tipizzato per
ogni regola. Rappresentare in fatti atomici TUTTE le condizioni identificate
(incluse quote bancarie, regola domande/eccezioni, green e allegati) insieme ai
riscontri aziendali e alle date supera i 14 posti. Non si amplia il contratto.
La fixture sintetica dimostra il compromesso esplicito: 14 fatti prioritari e
5 questions per perimetro non valutato, distinguendo capienza, dati aziendali
mancanti e contenuto non acquisito. Le questions non sostituiscono una
valutazione delle condizioni rinviate: quelle restano visibilmente da verificare.
Se anche 8 questions non bastano, il prompt richiede di dichiarare il conflitto
di capienza e il perimetro non valutato, senza compressioni o completezza implicita.

Il validatore non certifica l'osservanza semantica di questo prompt. Non e stato
aggiunto un rilevatore deterministico di pertinenza/completezza del linguaggio
naturale. Eventuali riscontri nel testo restano interpretazioni da revisionare.
Il miglioramento live NON e dimostrato e richiede una futura prova autorizzata.

## Verifiche e ripresa

- Replay v3/v0.5 congelato: richiesta e risposta originali byte per byte,
  stesso PARTIAL/UNKNOWN con 13 fatti, salvo timestamp esecuzione. Le omissioni
  storiche restano visibili e non fanno fallire artificialmente il vecchio schema.
- Output v3/v0.6 **sintetico** distinto: 14 fatti, riferimenti esatti, report
  PARTIAL/UNKNOWN; confronto importi da verificare, DNSH/sostenibilita espliciti,
  fonte corretta per ente/forma finanziaria/date; 5 lacune dichiarate.
- Schema wire identico al v3 storico. Payload simulato 47.738 byte contro limite
  100.000 invariato; vecchia richiesta 44.602 byte. Nessun trim automatico.
- 30 test script (gate CI completo degli script), inclusi cattura/replay e nuove
  regressioni reale/sintetico; 15 test API mirati su generazione e adapter.
  Ruff e pr-ready api/harness/docs; niente full suite API locale duplicata.

```powershell
python scripts/completeness_comparison_offline.py `
  --capture "$env:LOCALAPPDATA/AFOS/openrouter-dev/semantic-comparison-v3-01" `
  --output artifacts/completeness-offline-NEW
```

Solo MockTransport; nessuna configurazione, chiave o ledger letti dal replay.
Le fixture di valutazione sono marcate come cattura reale o costruzione sintetica.
`legacy_comparison_v3.py` serve solo alla selezione esplicita del prompt storico
nei probe, non e un fallback di produzione. Nuova CI da leggere una volta sul
commit pubblicato. Budget invariato 0/0/0; nessun grant, inferenza, runtime,
merge o deploy. Prossimo passo eventuale: revisione umana dei riscontri e nuova
autorizzazione separata prima di qualunque confronto live.
