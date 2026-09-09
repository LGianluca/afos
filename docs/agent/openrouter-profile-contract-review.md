# Verifica offline del contratto profilo sullo smoke sintetico

Base della consegna: 6f99186, inclusa diagnostica di provenienza e tutti i
precedenti cambi di routing, timeout e ledger. Nessuna inferenza, discovery,
modifica runtime, incremento budget o reset. Residuo da preservare: 2 POST/1 Exa.

## Evidenze esaminate insieme

- Messaggio user originale della conversazione 4a1fc5f6-d551-4849-b206-33fdd6526348,
  ID c0e8deab-6c18-4b59-83b8-d0e11fce6779, 906 caratteri, dichiarato interamente
  sintetico. Fixture JSON copiata dal DB con query read-only; SHA-256 UTF-8
  b73187235905f2e905813af06626e088cc664f83c3b8ee05c51193c0c9c29662.
- Prompt ResearchDrafting.profile e GUARD; serializzazione OpenRouter._structured
  nel runtime a24edee. Input composto solo da oggetti message_id/text dei messaggi
  user; assistant esclusi. Schema Profile presente sia nelle istruzioni sia in
  response_format.json_schema, strict=true.
- Schema: fatti con field, value, nature, message_id, quote; nessun campo extra.
  Field enum territory/activity/size/investment/amount/timing, nature
  USER_DECLARED/INFERRED. Value/quote da 1 a 1600 caratteri, massimo 12 fatti.
- Guard del runner: identificativo di messaggio user esistente, quote contenuta
  letteralmente nel relativo text; USER_DECLARED value contenuto in quote.
  Solo fatti USER_DECLARED univoci soddisfano i campi necessari alla discovery.

Ricostruita esclusivamente la richiesta in memoria con il codice live a24edee,
il messaggio originale e MockTransport: 4125 byte, stesso numero dell'audit.
Hash della richiesta ricomposta offline:
66da67767a641c805d8d69e0d13b8e5e4d02e2f57dcdcb0f9f8795ac515ae5fb.
L'hash storico della richiesta non fu acquisito: la coincidenza della dimensione
è una corroborazione, non una prova di identità crittografica col traffico live.
Il trasporto restituisce una risposta sintetica, nessuna rete provider. L'output
live non è recuperato, ricostruito o assunto uguale alle fixture attese.

## Esito: contratto coerente, nessuna normalizzazione richiesta

Il prompt precedente chiedeva già message_id, quote letterale e USER_DECLARED
value sottotesto di quote, vietando esplicitamente la normalizzazione di importi
e date. Non esiste un campo separato normalized_value/original_value: aggiungerlo
è vietato dallo schema. Non emerge una contraddizione dimostrata tra prompt,
schema e validatore nei quattro casi richiesti.

| Campo | Valore letterale valido dal messaggio | Riscritture USER_DECLARED rifiutate |
| --- | --- | --- |
| Importo | 40.000 EUR | 40000 EUR; 40.000 € |
| Data | gennaio 2027 | 2027-01; 1 gennaio 2027 |
| Dimensione | piccola impresa, con 12 addetti | PMI; small enterprise |
| Localizzazione | Torino, Piemonte, Italia | Turin, Piedmont, Italy; Torino (Piemonte) |

Anche estratti più brevi sono ammessi se letterali, per esempio piccola impresa;
non sono una normalizzazione. Escape JSON Unicode ammessi perché, dopo parsing,
mantengono gli stessi caratteri: \u2019 e l'apostrofo tipografico corrispondono;
l'apostrofo ASCII è diverso e una quote così alterata viene rifiutata.

INFERRED permette una formulazione inferenziale diversa dalla quote, ma richiede
comunque una quote letterale dal messaggio indicato e non conferma il campo
utente, né può da solo abilitare la discovery. Non è uno slot di normalizzazione.
Il validatore verifica la provenienza testuale, non dimostra semanticamente
ogni inferenza: questa limitazione preesistente resta esplicita, senza allentare
guard o promuovere inferenze a dichiarazioni.

## Modifica minima e regressioni

Non modificato il validatore. La diagnostica 6f99186 rimane inclusa. Prompt reso
più esplicito su copia dell'ID dall'oggetto input (non indice o ID conversazione),
quote contigua senza parafrasi/ellissi/correzioni, conservazione di caratteri,
normalizzazione vietata anche per dimensione/localizzazione, assenza di uno slot
normalizzato e divieto di usare INFERRED per aggirare i vincoli. Versione prompt
opportunity-research-v0.2 per distinguere i tentativi futuri dallo storico v0.1.

Fixture tratte dal messaggio originale, attesi costruiti a mano e dichiarati
offline: profilo completo valido; riscritture degli importi/date/dimensione/luogo
rifiutate; citazioni inventate o alterate, ID errati e riferimenti assistant
rifiutati; valori dichiarati non supportati rifiutati; Unicode JSON equivalente
ammesso, quote con apostrofo sostituito rifiutata; campi extra normalizzati
rifiutati; inferenza non usata come conferma. Test wire esegue il vero adapter
con HTTP finto e verifica messaggio/ID, schema richiesto e istruzioni.
40 test mirati (contratto smoke e runner) passati, Ruff verde. Nessuna full suite.

## Causa del fallimento e preparazione di un retry

Resta dimostrato il fallimento live nella provenienza del profilo, ma non quale
ID/quote/value fosse errato. Nessuna prova che l'ambiguità del prompt sia stata
la causa: la chiarificazione riduce un rischio senza promettere successo.
L'audit storico resta invariato, non contiene il profilo e non consente resume.

Per un singolo retry completo: applicare in seguito la versione con diagnostica
e prompt v0.2 tramite riavvio locale controllato, conservando ledger/audit e
stesso turno fallito. Il retry ripete profilo, discovery e confronto: richiede
3 POST e 1 Exa. Il residuo attuale 2/1 è insufficiente; serve autorizzazione
separata per +1 POST, nessuna ricerca aggiuntiva, senza azzerare lo storico.
Nessuno di questi interventi sul runtime/budget è stato eseguito nella verifica.
