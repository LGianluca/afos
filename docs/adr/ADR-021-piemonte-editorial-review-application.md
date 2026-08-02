# ADR-021 — Piemonte Editorial Review Application v0

## Stato

Accepted

## Contesto

Il packet `IT.PIE.VDPMI2026.EDITORIAL-REVIEW.PACKET.002` fotografa il Rule Pack
Piemonte `0.2.0` prima dell'applicazione. Il record set
`IT.PIE.VDPMI2026.EDITORIAL-RECORD-SET.002`, registrato da
`YEPA_RESEARCH_GIANLUCA_LAMMINO`, contiene dodici decisioni `APPROVE` del reviewer
`YEPA_RESEARCH_LLM_REVIEWER`. Gianluca Lammino ha verificato il report, confermato le
dodici decisioni e autorizzato la loro applicazione.

I contratti richiedono versioni SemVer ma non stabilivano l'incremento appropriato per
una transizione editoriale priva di modifiche normative o logiche. Mantenere `0.2.0`
avrebbe creato due payload semanticamente differenti con la stessa versione. Un
incremento MINOR a `0.3.0` avrebbe invece sovrastimato una modifica senza cambiamenti a
rationale, fonti normative, interpretazioni sostanziali, regole o test vector.

## Decisione

Il pack passa da `0.2.0` a `0.2.1`. PATCH rappresenta una transizione editoriale
metadata-only. Le versioni delle dodici interpretazioni restano invariate perché packet
e decisioni sono vincolati alle versioni originarie revisionate. Restano invariati anche
versioni, byte e semantic hash delle regole, rationale e source reference.

Il boundary puro `build_piemonte_editorial_review_application_plan`:

1. richiede tipi esatti e round-trip JSON dei due outcome;
2. verifica SHA-256 esterni autorizzati, ID e hash interni;
3. ricostruisce il packet dal Rule Pack `0.2.0` corrente e dai 25 artifact dichiarati;
4. richiede esattamente dodici `APPROVE`, reviewer autorizzato e decision record ID
   univoci;
5. produce all-or-nothing un piano hash-bound di tredici file;
6. limita le modifiche a pack version, tre campi di review per interpretazione,
   `pack_version` delle suite e relativi source hash nel manifest.

La CLI è un adapter separato. Verifica UTF-8 strict senza BOM, JSON bounded, chiavi
duplicate a ogni profondità, numeri non finiti e trailing JSON. La modalità di scrittura
prepara file temporanei, verifica ancora i pre-hash e conserva copie di rollback fino
alla rivalidazione completa del pack applicato. Il core non effettua scritture.

## Trust e autenticità

Sono distinti tre livelli:

- **integrità hash**: prova che artifact e binding non sono cambiati rispetto ai digest;
- **conferma umana**: la trust decision esplicita di Gianluca Lammino autorizza questo
  packet, questo record set e questo reviewer;
- **autenticità crittografica esterna**: non è fornita dagli SHA-256. Non esistono firma,
  certificato o attestazione di controllo dell'identità incorporati negli artifact.

Artifact legacy, packet diversi da `.002`, record set diversi da `.002` e decisioni
riferite a versioni o snapshot precedenti sono incompatibili e vengono rifiutati anche
se internamente hash-coherent.

## Recovery

Prima della sostituzione ogni file pianificato deve ancora coincidere con il pre-hash.
Un errore durante preparazione o staging non modifica il pack. Se una sostituzione
fallisce, l'adapter ripristina in ordine inverso le copie locali di rollback. Le copie
sono eliminate soltanto dopo draft validation e confronto del semantic hash applicato.
Un arresto non intercettabile del processo richiede il ripristino dei file
`.afos-rollback` prima di una nuova applicazione; il boundary rifiuta comunque pack
parziali o già modificati.

## Conseguenze

- Le dodici interpretazioni sono `APPROVED` e conservano le versioni revisionate.
- Le regole restano `DRAFT / UNVALIDATED / NOT_EXECUTABLE` e semanticamente identiche.
- Le suite cambiano esclusivamente `pack_version`.
- Manifest source hash, pack semantic hash, policy hash e golden downstream cambiano.
- Publication Readiness viene rieseguita realmente; il suo risultato non è forzato e
  non sostituisce le future attestazioni umane, approval o release.
