# Iperammortamento 2026 TIME source intake v0

## Scopo e confine

Questo incremento completa esclusivamente il fondamento documentale di
`IT.NAT.IPERAMM2026.INT.TIME.001` per il ramo degli investimenti nei beni degli
Allegati IV e V. Non contiene una decisione editoriale, non approva
un'interpretazione e non introduce requirement, fact path, evidence policy, regole,
test vector o artifact di governance. `TIME.001` resta `DRAFT`, priva di reviewer e
decision record.

Il decreto interministeriale 7 maggio 2026 definisce il completamento degli
investimenti negli Allegati IV e V tramite la data di effettuazione determinata
secondo l'articolo 109, commi 1 e 2, TUIR. Per gli investimenti FER resta invece
applicabile la data di fine lavori definita dallo stesso decreto. Il source intake non
unifica né modifica questi due percorsi.

## Scelta della fonte e porzione rilevante

Normattiva è stata scelta perché consente di selezionare il testo consolidato alla
baseline normativa `2026-07-20`. La sintassi temporale letterale
`!vig=2026-07-20` fissa la data di vigenza e non deve essere rimossa, alterata o
percent-encoded nel record del manifest.

La porzione necessaria è l'articolo 109, comma 1 e comma 2, lettere a) e b): il comma
1 contiene la regola generale di competenza, la lettera a) disciplina la data delle
cessioni e acquisizioni di beni e la lettera b) quella delle prestazioni e acquisizioni
di servizi. La lettera c) del comma 2 e i commi successivi non fondano il requisito
temporale rappresentato da `TIME.001`.

La fonte elettronica consolidata resa da Normattiva è una fonte ufficiale utile alla
ricostruzione della vigenza, ma non costituisce testo autentico. Il testo autentico
resta quello pubblicato nella Gazzetta Ufficiale. L'integrità dei byte recuperati prova
soltanto l'identità del byte stream acquisito e non attribuisce autenticità giuridica
al contenuto elettronico.

## Inventario byte-preserving

- source ID: `IT.NAT.IPERAMM2026.TUIR.ART109`;
- source version: `NORMATTIVA_DPR917_ART109_VIGENTE_2026-07-20`;
- autorità emanante: Presidente della Repubblica;
- pubblicazione originaria: `1986-12-31`;
- URI letterale: `https://www.normattiva.it/uri-res/N2Ls?urn:nir:presidente.repubblica:decreto:1986-12-22;917~art109!vig=2026-07-20`;
- recupero registrato: `2026-08-11T09:42:26+02:00`;
- formato effettivo: corpo della risposta HTTP HTML UTF-8;
- dimensione: `190975` byte;
- SHA-256 lowercase: `6b24cbe49f2cd052bcaf5a87082af344feed0d0808d6e75f783d4b26f80a2d91`;
- locator: `Articolo 109, comma 1 e comma 2, lettere a) e b), testo vigente al 20 luglio 2026`.

Due recuperi HTTP consecutivi e indipendenti hanno prodotto byte stream della stessa
dimensione, identici byte-per-byte e con lo stesso digest. Non è stata applicata
alcuna normalizzazione del testo, del markup, degli spazi o delle entità HTML.

## Riproducibilità residua

L'identità osservata nei due recuperi è un'evidenza puntuale, non una garanzia di
stabilità futura dell'HTML Normattiva. Una modifica del template, dei metadati o del
markup può cambiare il digest senza modificare il contenuto giuridico.

La CI resta offline: valida il record e il golden registrato, non accede alla rete e
non ricalcola il digest scaricando nuovamente la fonte. I `190975` byte non sono
versionati nel repository e devono essere conservati fuori Git in uno storage
immutabile e byte-preserving, insieme a URI, timestamp, content type, dimensione e
digest. Senza tale copia esterna non è garantita la riproducibilità byte-per-byte se
l'endpoint Normattiva cambia risposta.

## Invarianti

- pack `IT.NAT.IPERAMM2026` `0.2.1`, misura
  `LEGAL_BASELINE_2026-07-20` invariata;
- esattamente dodici interpretazioni `DRAFT`;
- soltanto `TIME.001` passa a `interpretation_version: 0.1.1` per il nuovo source ref;
- titolo, requisito e rationale di `TIME.001` restano invariati;
- le altre undici interpretazioni restano semanticamente invariate a `0.1.0`;
- `rule_files` e `test_vector_files` restano vuoti e la validazione produce zero
  compiled rule;
- nessun review packet, decision record, application artifact, approval, release o
  registry viene creato.
