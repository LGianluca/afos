# Iperammortamento 2026 Interpretations v0

## Scopo

Questo contratto introduce nel Rule Pack `IT.NAT.IPERAMM2026` `0.2.0` dodici
interpretazioni editoriali `DRAFT` per la sola pre-ammissibilità. La misura resta
`LEGAL_BASELINE_2026-07-20` e il registry delle sette fonti ufficiali resta invariato.

Le interpretazioni non sono decisioni, regole o test vector. Non approvano il pack,
non compilano regole, non producono esiti e non autorizzano publication, approval,
release o registry. `reviewed_by` e `decision_record_id` restano nulli.

## Confine dei fatti e delle evidenze

Ogni futura valutazione deve distinguere:

1. dato dichiarato dall'impresa;
2. evidenza documentale identificata e versionata;
3. qualificazione fiscale, giuridica, contabile o tecnica;
4. calcolo deterministico;
5. decisione normativa.

Una dichiarazione non corroborata non può produrre un esito favorevole. L'assenza del
fatto o dell'evidenza conduce in futuro a `UNKNOWN`; evidenze incompatibili conducono a
`CONFLICT`. Una futura regola potrà consumare soltanto fatti qualificati e provvisti di
provenienza.

## Inventario atomico

### `IT.NAT.IPERAMM2026.INT.SUBJ.001` — Titolarità di reddito d'impresa

- Dominio: pre-ammissibilità del soggetto.
- Natura: requisito.
- Requisito atomico: il soggetto è titolare di reddito d'impresa.
- Fonte primaria: `IT.NAT.IPERAMM2026.L199.COMMI427-436`,
  `GU_25G00212_30.12.2025_COMMI_427-436`.
- Locator: articolo 1, comma 427, soggetti titolari di reddito d'impresa.
- Fonti collegate: nessuna.
- Fatti necessari: qualifica fiscale del soggetto alla data rilevante.
- Evidenze necessarie: dichiarazioni e registri fiscali o altro esito ufficiale
  qualificato; la forma giuridica isolata non è sufficiente.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: enti con ramo commerciale, attività miste e qualifiche fiscali mutate.
- Sovrapposizioni: nessuna; non incorpora la struttura produttiva.
- Futura regola: predicato su un fatto fiscale qualificato, senza implementazione in
  questa versione.
- Casi limite: professionista senza reddito d'impresa; ente con ramo commerciale;
  qualifica assente; evidenze discordanti.

### `IT.NAT.IPERAMM2026.INT.SUBJ.002` — Struttura produttiva in Italia

- Dominio: pre-ammissibilità del soggetto e dell'investimento.
- Natura: requisito.
- Requisito atomico: esiste una struttura produttiva ubicata nel territorio dello
  Stato cui si riferisce l'investimento.
- Fonte primaria: legge n. 199/2025, articolo 1, comma 427.
- Locator collegato: decreto interministeriale 7 maggio 2026, articolo 1, comma 1,
  lettera m), definizione di struttura produttiva.
- Fatti necessari: unità o stabilimenti, particelle, ubicazione, finalità produttiva o
  di servizio e autonomia tecnico-funzionale e organizzativa.
- Evidenze necessarie: visura, catasto, titolo di disponibilità e documentazione
  organizzativa e produttiva.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: particelle contigue, siti condivisi, autonomia di unità locali.
- Sovrapposizioni: distinta da `INV.003`, che lega il singolo bene alla struttura.
- Futura regola: consumo di un esito qualificato sulla struttura, non semplice verifica
  della sede legale.
- Casi limite: sede legale senza attività; più unità; particelle non contigue; sito
  privo di autonomia.

### `IT.NAT.IPERAMM2026.INT.SUBJ.003` — Procedure concorsuali ostative

- Dominio: pre-ammissibilità del soggetto.
- Natura: esclusione.
- Requisito atomico: non ricorre alcuna situazione o procedimento ostativo tra quelli
  richiamati dal primo periodo del comma 428.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 428, primo periodo.
- Fonti collegate: nessuna delle leggi richiamate è incorporata come fonte autonoma nel
  corpus; la qualificazione resta esterna.
- Fatti necessari: stato della procedura, continuità aziendale e procedimenti in corso.
- Evidenze necessarie: registro ufficiale e provvedimenti giudiziari o amministrativi.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: altre procedure concorsuali, procedure speciali e momento rilevante.
- Sovrapposizioni: non incorpora le sanzioni interdittive di `SUBJ.004`.
- Futura regola: predicato negativo su una qualificazione giuridica complessiva.
- Casi limite: concordato in continuità; procedimento pendente; procedura chiusa;
  evidenza non aggiornata.

### `IT.NAT.IPERAMM2026.INT.SUBJ.004` — Sanzioni interdittive 231

- Dominio: pre-ammissibilità del soggetto.
- Natura: esclusione.
- Requisito atomico: l'impresa non è destinataria di una sanzione interdittiva ai
  sensi del decreto legislativo n. 231/2001.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 428, secondo periodo.
- Fatti necessari: esistenza, destinatario, vigenza e perimetro della sanzione.
- Evidenze necessarie: provvedimento o esito ufficiale qualificato.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: sospensione, scadenza ed effetti sul soggetto richiedente.
- Sovrapposizioni: distinta dalle procedure concorsuali.
- Futura regola: predicato negativo su un esito giuridico documentato.
- Casi limite: sanzione scaduta; misura cautelare; sanzione di soggetto collegato;
  conflitto tra registri.

### `IT.NAT.IPERAMM2026.INT.SUBJ.005` — Sicurezza sul lavoro

- Dominio: pre-ammissibilità del soggetto.
- Natura: condizione.
- Requisito atomico: sono rispettate le normative sulla sicurezza nei luoghi di lavoro
  applicabili nel settore dell'impresa.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 428, terzo periodo,
  segmento relativo alla sicurezza.
- Fatti necessari: normativa applicabile ed esito di conformità alla data rilevante.
- Evidenze necessarie: documentazione settoriale ed esito di controllo qualificato.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: non esiste nel corpus un documento universale che provi il requisito.
- Sovrapposizioni: nessuna; non incorpora gli obblighi contributivi.
- Futura regola: predicato su un esito upstream, senza inferenza dall'assenza di verbali.
- Casi limite: più stabilimenti; prescrizione sanata; controllo pendente; normativa non
  applicabile a una specifica unità.

### `IT.NAT.IPERAMM2026.INT.SUBJ.006` — Adempimenti contributivi

- Dominio: pre-ammissibilità del soggetto.
- Natura: condizione.
- Requisito atomico: sono correttamente adempiuti gli obblighi di versamento dei
  contributi previdenziali e assistenziali a favore dei lavoratori.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 428, terzo periodo,
  segmento relativo agli obblighi contributivi.
- Fatti necessari: esito contributivo e data di efficacia.
- Evidenze necessarie: DURC o altra evidenza ufficiale qualificata e temporalmente
  valida.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: soggetti privi di posizione e irregolarità successivamente sanate.
- Sovrapposizioni: nessuna; non incorpora la sicurezza sul lavoro.
- Futura regola: predicato positivo su un esito contributivo qualificato.
- Casi limite: DURC scaduto; regolarizzazione; assenza di posizione; dati discordanti.

### `IT.NAT.IPERAMM2026.INT.INV.001` — Novità del bene

- Dominio: pre-ammissibilità dell'investimento.
- Natura: requisito.
- Requisito atomico: ciascun bene oggetto dell'investimento è nuovo.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 429, lettere a) e b),
  requisito di novità.
- Fonte collegata: decreto interministeriale, articolo 2, comma 1.
- Fatti necessari: stato e storia del singolo bene.
- Evidenze necessarie: ordine, fattura, matricola, dichiarazione del fornitore e
  documentazione tecnica.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: beni dimostrativi, ricondizionati, componenti e revamping.
- Sovrapposizioni: distinta da strumentalità e classificazione tecnica.
- Futura regola: predicato per bene su un esito documentale qualificato.
- Casi limite: bene demo; bene mai usato ma già ceduto; linea con componenti usati;
  revamping sostanziale.

### `IT.NAT.IPERAMM2026.INT.INV.002` — Strumentalità del bene

- Dominio: pre-ammissibilità dell'investimento.
- Natura: requisito.
- Requisito atomico: ciascun bene è strumentale all'esercizio d'impresa.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, commi 427 e 429, riferimenti
  ai beni strumentali.
- Fonte collegata: decreto interministeriale, articolo 2, comma 1.
- Fatti necessari: funzione del bene, uso previsto e trattamento contabile.
- Evidenze necessarie: contratto, registro cespiti e dossier funzionale.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: beni merce, uso promiscuo, locazione finanziaria e beni condivisi.
- Sovrapposizioni: distinta da novità, destinazione e categoria normativa.
- Futura regola: predicato su qualificazione contabile e funzionale.
- Casi limite: bene destinato alla rivendita; uso parzialmente personale; leasing;
  utilizzo presso terzi.

### `IT.NAT.IPERAMM2026.INT.INV.003` — Destinazione alla struttura italiana

- Dominio: pre-ammissibilità dell'investimento.
- Natura: requisito.
- Requisito atomico: ciascun bene è destinato a una struttura produttiva ubicata nel
  territorio dello Stato.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 427, destinazione dei
  beni strumentali.
- Fatti necessari: relazione bene-struttura e destinazione operativa.
- Evidenze necessarie: cespite, documenti di consegna/installazione, planimetria e
  configurazione d'uso.
- Esito di verificabilità: verifica documentale e decisione umana.
- Ambiguità: beni mobili, remoti, condivisi o destinati a più siti.
- Sovrapposizioni: `SUBJ.002` qualifica la struttura; questa interpretazione qualifica
  il legame del bene.
- Futura regola: predicato per bene su un legame qualificato.
- Casi limite: trasferimento programmato; uso multi-sito; bene presso cliente; sito
  estero dello stesso soggetto.

### `IT.NAT.IPERAMM2026.INT.INV.004` — Categoria normativa dell'investimento

- Dominio: pre-ammissibilità dell'investimento.
- Natura: condizione.
- Requisito atomico: l'investimento ricade nel ramo dei beni degli Allegati IV/V oppure
  nel ramo FER del comma 429.
- Fonte primaria e locator: legge n. 199/2025, articolo 1, comma 429, lettere a) e b).
- Fonte collegata: decreto interministeriale, articolo 2, comma 1.
- Fatti necessari: categoria normativa candidata del singolo investimento.
- Evidenze necessarie: dossier tecnico sufficiente a instradare la successiva review.
- Esito di verificabilità: classificazione tecnica e decisione umana.
- Ambiguità: investimenti composti e componenti appartenenti a rami diversi.
- Sovrapposizioni: è solo routing; non incorpora requisiti tecnici, interconnessione,
  autoconsumo o dimensionamento.
- Futura regola: futura applicability di ramo, non esito conclusivo di ammissibilità.
- Casi limite: progetto misto; componente accessorio; categoria non determinabile;
  classificazioni confliggenti.

### `IT.NAT.IPERAMM2026.INT.INV.005` — Guardrail UE/SEE

- Dominio: pre-ammissibilità dell'investimento.
- Natura: condizione interpretativa negativa.
- Requisito atomico: per gli investimenti effettuati dal 1° gennaio 2026 non si
  applica il requisito originario di produzione del bene in UE o SEE.
- Fonte originaria: `IT.NAT.IPERAMM2026.L199.COMMI427-436`, articolo 1, comma 427,
  testo originario.
- Modifica collegata: `IT.NAT.IPERAMM2026.DL38-L88.ART7`, articolo 7, commi 1 e 3,
  soppressione ed efficacia.
- Fatti necessari: nessun fatto sull'origine geografica del bene.
- Evidenze necessarie: nessun documento aziendale sull'origine; il binding tra le due
  fonti è la provenienza del guardrail.
- Esito di verificabilità: verificabile strutturalmente e soggetto a review umana
  dell'interpretazione; non produce un esito di ammissibilità.
- Ambiguità: endpoint o copie che mostrano ancora il testo originario non prevalgono
  sulla modifica successiva.
- Sovrapposizioni: nessuna; non modifica il requisito italiano di destinazione del
  bene alla struttura produttiva.
- Futura regola: nessuna regola territoriale e nessun fact path sul paese di produzione.
- Casi limite: bene extra UE; testo originario isolato; investimento effettuato dal
  1° gennaio 2026; evidenze commerciali che reintroducono il requisito.

### `IT.NAT.IPERAMM2026.INT.TIME.001` — Completamento nel periodo

- Dominio: pre-ammissibilità dell'investimento.
- Natura: termine.
- Requisito atomico: la data di completamento qualificata ricade nell'intervallo
  inclusivo dal 1° gennaio 2026 al 30 settembre 2028.
- Fonte primaria: legge n. 199/2025, articolo 1, comma 427.
- Fonti collegate e locator: decreto interministeriale, articolo 1, comma 1, lettera l),
  definizione di completamento; lettera d), definizione di fine lavori; articolo 2,
  comma 1, intervallo di completamento.
- Fatti necessari: ramo normativo dell'investimento e data di completamento già
  qualificata.
- Evidenze necessarie: per Allegati IV/V documenti che consentano la qualificazione
  secondo l'articolo 109, commi 1 e 2, TUIR; per FER progetto, installazione, opere
  funzionali e comunicazione al gestore di rete rilevanti per la data di fine lavori.
- Esito di verificabilità: confronto automatico soltanto dopo verifica documentale e
  qualificazione umana della data.
- Ambiguità: beni complessi, consegna/installazione divergenti e determinazione
  fiscale ex articolo 109 TUIR.
- Sovrapposizioni: non incorpora novità, strumentalità, interconnessione, entrata in
  funzione, comunicazione di completamento o esito GSE.
- Futura regola: confronto inclusivo sulla data qualificata, con applicabilità di ramo
  determinata separatamente.
- Casi limite: entrambi gli estremi; un giorno prima o dopo; bene consegnato ma non
  completato; FER con opere o comunicazione al gestore di rete incomplete.

## Separazione dei cinque domini

La slice registra soltanto il primo dominio. Restano distinti e fuori perimetro:

1. pre-ammissibilità del soggetto e dell'investimento: le 12 interpretazioni sopra;
2. classificazione tecnica: Allegati IV/V, caratteristiche, interconnessione e FER;
3. calcolo quantitativo: fasce, cumulo, dimensionamento e costi massimi;
4. procedura GSE: preventiva, conferma, completamento e comunicazioni periodiche;
5. controlli post-fruizione: conservazione, sostituzione, decadenza e recupero.

## Invarianti strutturali

- il manifest contiene esattamente 12 interpretazioni `DRAFT` versione `0.1.0`;
- autore, fonti e locator sono espliciti;
- reviewer e decision record sono assenti;
- le sette fonti e i relativi golden restano invariati;
- `INV.005` riferisce sia la disposizione originaria sia la modifica successiva;
- `rule_files` e `test_vector_files` sono vuoti;
- non esistono directory `rules/`, `tests/` o `interpretations/` nel pack;
- la draft validation produce zero compiled rule;
- publication, execution, approval, release e registry restano disabilitati.

## Handoff

Una successiva PR di review editoriale dovrà acquisire decisioni indipendenti e
applicarle esplicitamente al manifest. Soltanto dopo l'approvazione delle
interpretazioni potranno essere proposti fact path, evidence policy, regole atomiche e
test vector sintetici in incrementi separati.
