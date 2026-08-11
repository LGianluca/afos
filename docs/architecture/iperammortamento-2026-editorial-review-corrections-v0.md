# Correzioni conseguenti alla review editoriale Iperammortamento 2026

## Provenienza della review

La review reale ha valutato il packet
`IT.NAT.IPERAMM2026.0.2.1.EDITORIAL-INTERPRETATION-REVIEW-PACKET.001`, con
`packet_sha256`
`ddcc9f592e4579b0b63fb8c519ded70442442878fb365f809c3444836a7ecf1b`.
Il record set risultante è
`IT.NAT.IPERAMM2026.0.2.1.EDITORIAL-INTERPRETATION-REVIEW-RECORD-SET.001`, con
`record_set_sha256`
`5c0e7ee74b523809f4c9fd873b031070c407f9fdc9a5c53c0e751a21c9e28ce8`.

Il reviewer dichiarato è il sistema automatizzato
`YEPA_RESEARCH_LLM_REVIEWER`, piattaforma `OPENAI`, modello `gpt-5.6-sol`.
La review usa `reviewed_at` `2026-08-11T10:29:19Z` e ha prodotto
10 `APPROVED`, 2 `CHANGES_REQUESTED`, 0 `REJECTED`.

## Rilievi e correzioni

`IT.NAT.IPERAMM2026.INT.SUBJ.002@0.1.0`, decision SHA-256
`d5ea8983b9d3c284fcc80bf815f25a408ac72797722c575ab0df66b762d3fa40`,
ometteva dalla definizione di struttura produttiva il requisito della medesima
particella catastale o di particelle contigue. La versione `0.1.1` riproduce tutti gli
elementi dell'articolo 1, comma 1, lettera m), del decreto 7 maggio 2026 e mantiene
distinta la localizzazione degli investimenti FER disciplinata dall'articolo 8. In
particolare non trasferisce ai beni FER un vincolo generale di contiguità: le alternative
relative a particelle della struttura, particelle differenti collegate tramite POD
esistenti e autoconsumo a distanza nella medesima zona di mercato restano una verifica
separata e fail-closed.

`IT.NAT.IPERAMM2026.INT.SUBJ.006@0.1.0`, decision SHA-256
`9588e5736edb4f9e8d3ef3f826d7fec89bb22b6735aa60e22ec28f650d9d3eb7`,
generalizzava il requisito verso una categoria contributiva più ampia. La versione
`0.1.1` è limitata al corretto adempimento degli obblighi di versamento dei contributi
previdenziali e assistenziali a favore dei lavoratori. Il requisito resta distinto dalla
sicurezza sul lavoro e fail-closed; DURC o documenti analoghi potranno essere evidenze
future, senza sostituire o ampliare la disposizione normativa.

## Conseguenze di governance

Il pack passa da `0.2.1` a `0.2.2`, ma tutte le dodici interpretazioni restano `DRAFT`,
con `reviewed_by` e `decision_record_id` nulli. Non viene applicata nessuna delle dieci
decisioni `APPROVED`: la modifica del manifest cambia il contenuto sottoposto a review,
invalida il binding del packet precedente e impedisce il riuso delle decisioni.

È necessario generare in una fase successiva un nuovo packet editoriale completo per
tutte le dodici interpretazioni. Nessun application plan è stato generato o autorizzato.
Il packet, il decision catalog e il record set reali precedenti sono conservati come
artifact esterni, fuori dal repository Git, e non sono copiati integralmente in questo
documento.
