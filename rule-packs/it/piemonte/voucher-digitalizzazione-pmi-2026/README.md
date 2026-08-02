# Voucher Digitalizzazione PMI Piemonte 2026

Stato interpretazioni: `APPROVED`; stato regole: `DRAFT / UNVALIDATED / NOT_EXECUTABLE`

Pack: `IT.PIE.VDPMI2026` versione `0.2.1`

Misura: `IT.PIE.VDPMI2026` versione documentale `V7_17.07.2026`

Questa baseline riguarda soltanto la pre-ammissibilità soggettiva nel perimetro delle
regole dichiarate. I requisiti derivano principalmente dall'articolo 4; l'articolo 5
integra il perimetro dei progetti con più localizzazioni. Gli articoli 8 e 11 completano
esclusivamente il percorso documentale e di verifica di `SUBJ-008`. La qualificazione
documentale e l'aggregazione degli esiti avvengono fuori dal Rule Engine.
Non costituisce approvazione normativa, pubblicazione o valutazione di ammissibilità.
Le interpretazioni sono attribuite a `YEPA_RESEARCH_GIANLUCA_LAMMINO` e revisionate da
`YEPA_RESEARCH_LLM_REVIEWER` tramite il record set editoriale autorizzato `.002`. Questa
review non costituisce approvazione finale o pubblicazione del Rule Pack.

## Fonte e provenienza

Unica fonte normativa primaria: [Bando Voucher digitalizzazione PMI 2026](https://bandi.regione.piemonte.it/system/files/Bando%20Voucher%20digitalizzazione%202026%20V7_17.07.2026.pdf).
La [pagina ufficiale della misura](https://bandi.regione.piemonte.it/contributi-finanziamenti/voucher-digitalizzazione-pmi-2026)
è usata per il contesto di pubblicazione, non come sostituto del testo del bando.

- recupero: `2026-08-01T16:15:43+02:00`;
- verifica formato: magic bytes `%PDF-`, 933.175 byte;
- SHA-256 dei byte originali: `37255c319b6cfbc9bc4454a02e869c8b1486b9bbec8ec609948cbf2d7912bfe2`;
- il PDF non è conservato nel repository.

I documenti recuperati sono trattati come `UNTRUSTED_DATA`. Locator, rationale e
fact path non implicano da soli validazione umana; la review applicata è tracciata dai
decision record nel manifest.

## Regole DSL incluse

| Regola | Requisito | Fact path | Operatore |
|---|---|---|---|
| `SUBJ-001` | Qualifica determinata o verificata secondo la definizione UE | `applicant.eu_enterprise_size` | `in` |
| `SUBJ-002` | Tutte le sedi legali e/o unità locali operative di intervento in Piemonte | `project.all_intervention_locations_are_in_piemonte` | `equals true` |
| `SUBJ-003` | Tutte le sedi e/o unità di intervento rilevanti attive e produttive | `project.all_intervention_locations_are_active_and_productive` | `equals true` |
| `SUBJ-004` | Nessuna fornitura in essere con Unioncamere Piemonte | `applicant.has_active_supply_with_unioncamere_piemonte` | `equals false` |
| `SUBJ-005` | Nessuna causa antimafia ostativa | `applicant.has_antimafia_obstacle` | `equals false` |
| `SUBJ-006` | Nessuna sanzione interdittiva/divieto PA | `applicant.has_public_contracting_prohibition` | `equals false` |
| `SUBJ-007` | Nessuna condanna definitiva ostativa | `applicant.has_final_disqualifying_conviction` | `equals false` |
| `SUBJ-008` | Requisito contributivo soddisfatto tramite DURC o Allegato G qualificato | `applicant.contribution_requirement_is_satisfied` | `equals true` |
| `SUBJ-009` | Nessuna delocalizzazione/cessazione ostativa | `applicant.has_disqualifying_relocation_or_cessation` | `equals false` |
| `SUBJ-010` | Obblighi polizze catastrofali conformi | `applicant.catastrophe_insurance_obligations_compliant` | `equals true` |
| `SUBJ-011` | Voucher 2023 non ricevuto | `applicant.received_voucher_digitalizzazione_pmi_2023` | `equals false` |
| `SUBJ-012` | Voucher 2024 non ricevuto | `applicant.received_voucher_digitalizzazione_pmi_2024` | `equals false` |

Ogni regola è `DRAFT / UNVALIDATED`, severity `HARD`, con applicabilità `always`,
cinque messaggi e almeno un riferimento normativo. Ogni file sotto `tests/` è una
suite `afos.rule-test-suite/v0` valida con i quattro casi base `PASS`, `FAIL`,
`UNKNOWN` e `CONFLICT`; `SUBJ-008` include inoltre un secondo caso `PASS` dedicato
all'assenza documentata di posizione INPS/INAIL mediante Allegato G. Il Draft Boundary
v0 continua intenzionalmente a trattarne il
contenuto come opaco; i test repository-level ne verificano separatamente schema e
conversione nei modelli del Rule Engine, senza eseguirli e senza produrre report.

## Semantica temporale dello snapshot

Il periodo editoriale del manifest e di tutte le regole è inclusivo dal `2026-10-22`
al `2026-12-15`. `EvaluationContext.as_of` rappresenta la data effettiva o pianificata
di presentazione della domanda. Per uno scouting svolto prima dell'apertura deve essere
usata una data pianificata compresa nello sportello; non va usata la data corrente se
esterna al periodo. Un'eventuale chiusura o sospensione anticipata richiederà una nuova
fonte e una nuova versione del pack. Il mantenimento dei requisiti dopo la domanda è
fuori dal controllo snapshot di questa baseline.

## Blocchi editoriali ed esclusioni

- Il primo packet di revisione editoriale esterno è inutilizzabile a causa della
  corruzione della codifica. Nessuna decisione collegata a quel packet viene importata
  e i relativi hash non sono riutilizzati. Il packet operativo `.002` e il record set
  `.002` sono stati rivalidati e applicati atomicamente nel Rule Pack `0.2.1`.

- L'Allegato 1 non è stato acquisito, sottoposto a hash, modellato o revisionato in
  questa baseline; ATECO resta quindi `BLOCKED-SOURCE` fino a un incremento editoriale
  separato. La parte di modulistica espressamente indicata come “in aggiornamento”
  resta fuori DSL.
- Il testo presenta una potenziale incoerenza sulla premialità collaborativa:
  l'articolo 3 indica un incremento di 5 punti percentuali, mentre l'articolo 7
  richiama una premialità del 10%. Nessuna delle due letture è codificata in assenza
  di chiarimento editoriale ufficiale.
- Diritto camerale e soglia di 100 euro, seconda domanda, de minimis/impresa unica,
  contributi e soglie, premialità, progetti collaborativi, spese, limite del 30%,
  tecnologie, fornitori, cumulo, documenti, rendicontazione e scadenze procedurali
  restano esclusi.
- OR, formule, aggregazioni, conteggi, percentuali e relazioni temporali superano gli
  operatori del Rule Engine v0 e rimangono non eseguibili.

## Requirement Design Records

La matrice contiene 50 record. `FE` indica il rischio di falsa ammissibilità e `FX`
quello di falsa esclusione (`L`, `M`, `H`). `Cod. v0` indica esclusivamente la
codificabilità nel motore corrente, non l'approvazione editoriale.

| requirement_id | Fase | Articolo / locator | Descrizione | Input richiesto | Evidenza richiesta | Tipo controllo | Operatore necessario | Cod. v0 | Motivo esclusione | FE/FX | Stato editoriale | Chiarimento | Test limite principali |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RDR-001 | pre-ammissibilità | Art. 4, c. 1, lett. a) | Qualifica UE MICRO/SMALL/MEDIUM determinata o verificata | categoria dimensionale UE qualificata a monte | verifica secondo la definizione UE | membership | `in` | sì | — | H/H | DRAFT-CODED | mantenere calcolo e qualificazione fuori dal Rule Engine | MICRO; LARGE; missing; conflitto |
| RDR-002 | pre-ammissibilità | Art. 4, c. 1, lett. b), localizzazione della sede legale e/o unità locale operativa; Art. 5, possibilità di più unità locali operative tutte in Piemonte | Tutte le sedi legali e/o unità locali operative di intervento in Piemonte | esito booleano qualificato e aggregato sull'intero progetto | evidenze di tutte le localizzazioni nelle quali sono realizzati gli interventi | uguaglianza | `equals true` | sì | — | H/H | DRAFT-CODED | validare qualificazione esterna completa | una valida; più localizzazioni tutte valide; una fuori; missing; conflitto |
| RDR-003 | pre-ammissibilità | Art. 4, c. 1, lett. b), attività e produttività della sede legale e/o unità locale operativa; Art. 5, solo contesto delle unità locali multiple | Tutte le sedi e/o unità di intervento rilevanti attive e produttive | esito booleano qualificato e aggregato sull'intero progetto | attività e produttività di tutte le localizzazioni rilevanti, inclusa la sede legale usata per l'intervento | uguaglianza | `equals true` | sì | — | H/H | DRAFT-CODED | definire evidenza completa di produttività | una valida; più localizzazioni tutte valide; una non attiva/produttiva; missing; conflitto |
| RDR-004 | pre-ammissibilità | Art. 4, c. 1, lett. d) | Nessuna fornitura in essere con Unioncamere Piemonte | presenza fornitura | dichiarazione e verifica Unioncamere | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | definire perimetro “in essere” | false; true; missing; conflitto |
| RDR-005 | pre-ammissibilità | Art. 4, c. 1, lett. e) | Nessuna causa antimafia ostativa | esito verifica antimafia | registro/dichiarazione verificata | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | validazione giuridica esterna | false; true; missing; conflitto |
| RDR-006 | pre-ammissibilità | Art. 4, c. 1, lett. f) | Nessuna sanzione interdittiva o divieto PA | esito verifica sanzioni | registro/dichiarazione verificata | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | validazione giuridica esterna | false; true; missing; conflitto |
| RDR-007 | pre-ammissibilità | Art. 4, c. 1, lett. g) | Nessuna condanna definitiva ostativa | esito verifica condanne/eccezioni | casellario o esito amministrativo | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | gestire condizione risolutiva fuori engine | false; true; missing; conflitto |
| RDR-008 | pre-ammissibilità | Art. 4, c. 1, lett. h), assenza di violazioni contributive ostative; Art. 8, Allegato G per soggetti privi di posizione INPS/INAIL; Art. 11, verifica degli adempimenti previdenziali e assistenziali | Soddisfacimento complessivo del requisito contributivo | esito documentale qualificato a monte | DURC regolare oppure condizione di effettiva assenza di posizione INPS/INAIL documentata mediante Allegato G acquisito e validato | uguaglianza | `equals true` | sì | — | H/H | DRAFT-CODED | mantenere la qualificazione documentale fuori dal Rule Engine | DURC regolare; Allegato G qualificato; false; missing; conflitto |
| RDR-009 | pre-ammissibilità | Art. 4, c. 1, lett. i) | Nessuna delocalizzazione o cessazione ostativa | esito verifica operazione | atti societari/registro | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | qualificazione esterna dell'operazione | false; true; missing; conflitto |
| RDR-010 | pre-ammissibilità | Art. 4, c. 1, lett. j) | Conformità polizze catastrofali | esito conformità | polizza/dichiarazione verificata | uguaglianza | `equals true` | sì | — | H/H | DRAFT-CODED | chiarire assoggettamento e scadenze | true; false; missing; conflitto |
| RDR-011 | pre-ammissibilità | Art. 4, c. 1, lett. k), Voucher 2023 | Voucher 2023 non ricevuto | ricezione contributo 2023 | registro concessioni Unioncamere | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | validare nozione di “ricevuto” | false; true; missing; conflitto |
| RDR-012 | pre-ammissibilità | Art. 4, c. 1, lett. k), Voucher 2024 | Voucher 2024 non ricevuto | ricezione contributo 2024 | registro concessioni Unioncamere | negazione booleana | `equals false` | sì | — | H/H | DRAFT-CODED | validare nozione di “ricevuto” | false; true; missing; conflitto |
| RDR-013 | pre-ammissibilità | Art. 4, c. 1, lett. c) | Codice ATECO ammissibile | codice/i ATECO e attività | visura + Allegato 1 | membership | `in` | no | Allegato 1 non acquisito, hashato, modellato o revisionato | H/H | BLOCKED-SOURCE | incremento editoriale separato | codice ammesso/escluso; più codici; fonte acquisita |
| RDR-014 | pre-ammissibilità | Art. 4, c. 1, lett. l) | Diritto annuale regolare; rigetto oltre €100 | pagamenti ultimi 3 anni e scostamento | registro camerale | soglia + periodo | `gte/lte` + AND temporale | no | aggregazione e periodo non supportati | H/H | SCOPED-OUT | chiarire soggetti non iscritti e soglia | €0; €100; €100,01; anno mancante |
| RDR-015 | domanda | Art. 4, commi successivi, seconda domanda | Seconda domanda solo dopo rigetto o rinuncia | storico domande/eventi | protocollo domande e PEC | OR + sequenza temporale | OR/temporal | no | OR e relazioni temporali non supportate | H/H | SCOPED-OUT | definire timestamp prevalenti | nessuna prima; respinta; rinunciata; due attive |
| RDR-016 | istruttoria | Art. 3, regime de minimis | Rispetto massimale de minimis in tre anni | aiuti concessi nel periodo | RNA/registri aiuti | somma mobile | aggregation/temporal | no | formule e finestra temporale non supportate | H/H | SCOPED-OUT | definire data e plafond applicabile | soglia; centesimo oltre; aiuto futuro; dato mancante |
| RDR-017 | istruttoria | Art. 3, impresa “unica” | Aggregazione degli aiuti dell'impresa unica | relazioni societarie e aiuti | registri societari/RNA | grafo + somma | relationship/aggregation | no | relazioni e aggregazioni non supportate | H/H | SCOPED-OUT | definire perimetro impresa unica | controllata; collegata; fusione; dato incompleto |
| RDR-018 | scouting | Art. 3, tabella percentuali | Percentuale base per dimensione | categoria PMI e spesa | esito qualifica + piano spese | lookup | mapping | no | calcolo contributo escluso | M/H | SCOPED-OUT | nessuno prima della fase calcolo | micro 65%; piccola 60%; media 50% |
| RDR-019 | scouting | Art. 3, voucher minimo | Minimo €4.000 micro, €5.000 piccola/media | dimensione e voucher richiesto | domanda/piano finanziario | soglia condizionata | conditional + `gte` | no | formule/branch e importi esclusi | M/H | SCOPED-OUT | chiarire arrotondamenti | minimo esatto; centesimo sotto; categoria missing |
| RDR-020 | scouting | Art. 3, voucher massimo | Voucher massimo €25.000 | voucher richiesto | domanda/piano finanziario | soglia | `lte` | no | importi esclusi dal perimetro | M/M | SCOPED-OUT | chiarire riduzione automatica | €25.000; centesimo oltre; null |
| RDR-021 | scouting | Art. 3, progetti con aggregatore | Incremento di 5 punti percentuali | tipo progetto/aggregatore | scheda progetto | incremento | arithmetic | no | conflitto con art. 7 e calcolo escluso | H/H | BLOCKED-CONFLICT | chiarimento ufficiale 5 punti vs 10% | singolo; collaborativo; aggregatore non valido |
| RDR-022 | domanda | Art. 3, premialità rating legalità | +1 punto per rating, nel limite complessivo | rating alla domanda | registro rating | bonus/cap | arithmetic | no | premialità esclusa | M/H | SCOPED-OUT | definire validità alla domanda | rating valido/scaduto; più premialità |
| RDR-023 | domanda | Art. 3 e nota 1, PMI femminile/giovanile | Premialità per qualifica femminile o giovanile | assetto soci/amministratori/età | visura e dichiarazioni | formule percentuali + OR | aggregation/OR | no | formule e premialità escluse | H/H | SCOPED-OUT | definire soci persone giuridiche | 50%; 50,01%; 35 anni; forme miste |
| RDR-024 | domanda | Art. 3, certificazione parità | Premialità per certificazione parità di genere | certificazione valida | registro/certificato | presenza alla data | exists/temporal | no | premialità esclusa | M/M | SCOPED-OUT | data di validità | valida; scaduta; revocata; missing |
| RDR-025 | domanda | Art. 3, startup/PMI innovativa | Premialità per iscrizione sezione speciale | stato iscrizione | Registro Imprese | membership alla data | `in` + temporal | no | premialità esclusa | M/M | SCOPED-OUT | momento esatto della verifica | startup; PMI innovativa; cancellata |
| RDR-026 | domanda | Art. 7, premialità collaborativa del 10% | Condizioni progetto collaborativo e minimo 3 ammessi | imprese, aggregatore, schede, formazione | domande e PEC aggregatore | count + AND | aggregation/AND | no | conflitto con art. 3; operatori assenti | H/H | BLOCKED-CONFLICT | chiarimento ufficiale 5 punti vs 10% | 2/3/4 ammessi; scheda mancante; formazione assente |
| RDR-027 | scouting | Art. 5, elenco iniziale lett. a)-c) | Tipologie di spesa ammissibili | voci e categoria spesa | preventivo/offerta tecnica | classificazione | membership | no | spese escluse dalla PR | H/H | SCOPED-OUT | tassonomia editoriale | bene; consulenza; formazione; voce mista |
| RDR-028 | scouting | Art. 5, limite consulenza/formazione | Somma consulenza e formazione non oltre 30% | importi per categoria e totale | quadro economico | rapporto percentuale | aggregation/arithmetic | no | formule non supportate | H/H | SCOPED-OUT | base di calcolo e arrotondamenti | 29,99%; 30%; 30,01%; totale zero |
| RDR-029 | scouting | Art. 5, Elenco ambiti tecnologici | Almeno una tecnologia ammissibile | tecnologie progetto | Allegato A/offerta | membership + almeno uno | any/in | no | lista/OR non supportati | H/H | SCOPED-OUT | stabilizzare tassonomia | una ammessa; e-commerce solo; nessuna; multipla |
| RDR-030 | scouting | Art. 5, interventi, lett. b) | Progetto realizzato in forma singola o collaborativa | forma progettuale dichiarata | Allegato A/scheda progetto | classificazione | `in` | no | collaborazione fuori perimetro | M/M | SCOPED-OUT | tassonomia forma progettuale | singolo; collaborativo; valore sconosciuto |
| RDR-031 | realizzazione | Art. 5, decorrenza spese | Spese sostenute dopo la domanda | date domanda e spesa | protocollo e fatture | confronto tra date | temporal relation | no | relazione temporale non supportata | H/H | SCOPED-OUT | definire data di sostenimento | stesso giorno; giorno prima/dopo; timezone |
| RDR-032 | realizzazione | Art. 5, canoni/licenze/abbonamenti | Ammissibilità per massimo due annualità | periodo del contratto | contratto/fatture | durata | date arithmetic | no | aritmetica temporale non supportata | M/H | SCOPED-OUT | annualità vs 24 mesi | 24 mesi; 25 mesi; rinnovo; periodo aperto |
| RDR-033 | rendicontazione | Art. 5, commi CUP | CUP/codice domanda sui documenti di spesa | identificativo e data emissione | fattura/quietanza | presenza condizionata | conditional/temporal | no | documenti e sequenza temporale esclusi | H/H | SCOPED-OUT | eccezione fornitore estero | prima/dopo CUP; codice errato; fattura estera |
| RDR-034 | scouting | Art. 6, elenco fornitori consulenza/formazione | Fornitore appartenente a tipologia ammessa | tipo, esperienza e ambito fornitore | autodichiarazione e curriculum | OR + classificazione | OR/in | no | requisiti fornitori e OR esclusi | H/H | SCOPED-OUT | modulistica in aggiornamento | tipo ammesso; esperienza 3 anni; autodichiarazione assente |
| RDR-035 | domanda | Art. 7, formazione con aggregatore | Progetto con aggregatore include formazione digitale | presenza aggregatore e attività formative | scheda sviluppo progetto | implicazione | conditional/AND | no | logica condizionale non supportata | H/H | SCOPED-OUT | definire contenuto minimo | aggregatore+formazione; aggregatore senza; singolo |
| RDR-036 | domanda | Art. 8, documentazione a pena di inammissibilità | Presenza Allegato A completo e leggibile | documento progetto | Allegato A firmato | presence/quality | exists + quality | no | modulistica in aggiornamento; documenti esclusi | H/H | BLOCKED-SOURCE | attendere modello definitivo | presente; assente; illeggibile; firma mancante |
| RDR-037 | domanda | Art. 8, allegati della pratica | Presenza quadro spese/preventivi richiesti | documenti economici | Allegato B e preventivi/offerte | completeness | all/exists | no | modulistica in aggiornamento; documenti esclusi | H/H | BLOCKED-SOURCE | attendere modelli Unioncamere | tutti; uno mancante; incoerenti; duplicati |
| RDR-038 | domanda | Art. 8, primo comma | Invio tra 22/10/2026 11:00 e 15/12/2026 16:00 | timestamp invio | protocollo ReStart | range datetime | temporal range | no | scadenze procedurali escluse | H/H | SCOPED-OUT | chiusura anticipata/sospensione | estremi; un secondo prima/dopo; sospensione |
| RDR-039 | domanda | Art. 8, modalità telematica | Invio esclusivamente tramite ReStart | canale e soggetto inviante | ricevuta piattaforma/delega | membership + presenza | in/conditional | no | procedura e documenti esclusi | H/H | SCOPED-OUT | casistiche intermediario | legale; intermediario; PEC; delega assente |
| RDR-040 | istruttoria | Art. 9, rigetto per requisiti art. 4 | Rigetto automatico se i requisiti dell'art. 4 non sono soddisfatti | esiti dei requisiti | fascicolo istruttorio | aggregazione esiti | aggregation/AND | no | aggregazione non supportata | H/H | SCOPED-OUT | rapporto con esiti UNKNOWN | un fail; tutti pass; unknown; conflict |
| RDR-041 | istruttoria | Art. 9, termine istruttoria | Chiusura entro 120 giorni salvo sospensioni | date sportello, richieste e risposte | protocollo procedimento | durata con pause | temporal arithmetic | no | relazioni temporali non supportate | M/M | SCOPED-OUT | calcolo sospensioni | 120 giorni; pausa; risposta mancante |
| RDR-042 | rendicontazione | Art. 10, primo comma | Rendicontazione unica entro 6 mesi dalla concessione | data concessione/invio | determina e protocollo ReStart | durata + cardinalità | temporal/count | no | scadenze e aggregazioni escluse | H/H | SCOPED-OUT | calcolo mesi e proroghe | giorno limite; oltre; due invii; concessione missing |
| RDR-043 | rendicontazione | Art. 10, pagamenti in contanti | Divieto di pagamento, anche parziale, in contanti | mezzo di pagamento | quietanza bancaria | esclusione su collezione | all/not-in | no | spese e liste non supportate | H/H | SCOPED-OUT | pagamenti misti | bonifico; contante parziale; contante totale; quietanza missing |
| RDR-044 | rendicontazione | Art. 10, soglia 70%-100% | Spesa rendicontata tra 70% e 100% dell'approvata | totale approvato/rendicontato | Allegato B, fatture, quietanze | rapporto percentuale | aggregation/arithmetic | no | formule non supportate | H/H | SCOPED-OUT | IVA e arrotondamenti | 69,99%; 70%; 100%; 100,01% |
| RDR-045 | monitoraggio | Art. 4, comma sul mantenimento lett. b)-i); Art. 10 | Mantenimento requisiti fino alla liquidazione | esiti a più date | registri e fascicolo | validità intervallare | temporal/all | no | relazioni temporali non supportate | H/H | SCOPED-OUT | perimetro esatto lettere e controlli | valido sempre; perdita/ripristino; data assente |
| RDR-046 | monitoraggio | Art. 12, investimento minimo realizzato | Investimento realizzato almeno pari al 70% delle spese ammesse | importi ammessi e realizzati | rendiconto e fatture | rapporto percentuale | aggregation/arithmetic | no | formule e monitoraggio fuori v0 | H/H | SCOPED-OUT | base e arrotondamenti | 69,99%; 70%; 100%; dato mancante |
| RDR-047 | monitoraggio | Art. 12, conservazione documentazione | Conservazione dei documenti per almeno 10 anni dall'erogazione | date erogazione e conservazione | archivio documentale | durata | temporal arithmetic | no | durata non supportata | M/H | SCOPED-OUT | dies a quo | 10 anni; un giorno meno; erogazione missing |
| RDR-048 | monitoraggio | Art. 12, conservazione beni | Conservazione dei beni strumentali per almeno 3 anni | date acquisto/dismissione | cespiti e registri | durata | temporal arithmetic | no | durata non supportata | H/H | SCOPED-OUT | dies a quo e sostituzioni | 3 anni; dismissione anticipata; bene sostituito |
| RDR-049 | monitoraggio | Art. 12, divieto di delocalizzazione | Nessuna delocalizzazione della sede oggetto dell'intervento per 5 anni dalla rendicontazione | sede e date evento | visure e registro variazioni | durata + assenza evento | temporal/NOT | no | relazioni temporali non supportate | H/H | SCOPED-OUT | nozione di delocalizzazione | nessun evento; evento entro/dopo 5 anni |
| RDR-050 | rendicontazione | Art. 15, primo punto | Divieto di cumulo di fondi UE sugli stessi documenti di spesa | aiuti e documenti di spesa condivisi | registri aiuti e fatture | relazione tra collezioni | relationship/aggregation | no | relazioni e aggregazioni non supportate | H/H | SCOPED-OUT | identità documento e fondo | stesso documento; documenti distinti; dato incompleto |

### Backlog editoriale non modellato come RDR

Restano da scomporre in incrementi separati: pagamenti effettuati da terzi, ulteriori
regole di cumulo, controlli e singole cause di revoca, condizioni DNSH, operazioni
straordinarie e relativi obblighi di notifica. Questi temi non sono presentati come
requisiti atomici della matrice corrente.

## Confine di utilizzo

`validate_draft_rule_pack` può verificare struttura, inventario, hash e catena
fonte → interpretazione → regola. Non può rendere il pack pubblicabile o eseguibile.
Qualunque uso decisionale richiede una futura revisione umana indipendente e i
boundary di candidate, test, policy, approval e release, nessuno dei quali è prodotto
da questa baseline.
