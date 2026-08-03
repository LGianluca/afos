# Piemonte Governed Approval Artifacts v1

## Scopo

La CLI:

```text
python -m afos_api.rule_packs.piemonte_publication_artifacts_cli
```

esporta su stdout l'unico envelope upstream accettato direttamente dal comando
`piemonte_publication_approval_cli packet`. Non genera review evidence, attestazioni,
approval, release, executable pack o registry.

## Interfaccia

Gli argomenti obbligatori sono:

```text
--pack-root
--candidate-id
--candidate-created-at
--candidate-created-by
--run-id
--executed-at
--executed-by
--evaluation-id
--evaluated-at
--evaluated-by
```

I timestamp sono UTC nel formato chiuso dei contratti AFOS e devono rispettare:

```text
candidate-created-at <= executed-at <= evaluated-at
```

Non esistono default per ID, actor o timestamp. La root viene fornita esplicitamente e
caricata soltanto tramite `validate_draft_rule_pack`,
`load_declared_candidate_documents` e `parse_editorial_yaml`. La policy non viene
duplicata: proviene da `build_piemonte_publication_policy` durante l'unica esecuzione
del boundary `build_piemonte_publication_readiness`.

L'argument vector è bounded e accetta soltanto stringhe built-in; ID e actor sono
limitati a 100 caratteri e al pattern chiuso dei contratti, la path a 1024 caratteri e
i timestamp alla forma esatta di 20 caratteri. String subclass, liste al posto della
tuple programmatica, blank, caratteri di controllo e metadata sovradimensionati sono
rifiutati prima dell'accesso al filesystem. Root mancanti, file usati come root,
symlink e reparse point sono rifiutati dai preflight e loader consolidati.

Il processo cattura candidate outcome, test run outcome, policy e policy outcome
prodotti da quella esecuzione. Ogni boundary upstream viene invocato al massimo una
volta. Prima della serializzazione, outcome e artifact devono avere tipo esatto,
superare il round-trip Pydantic e avere status `READY`, `COMPLETED/PASSED`,
`COMPLETED/SATISFIED` e `READY_FOR_HUMAN_REVIEW`. I digest del bundle vengono
confrontati con candidate, report, policy ed evaluation.

La verifica autonoma confronta anche manifest, pack semantic hash, catalogo dei 25
documenti, 12 regole, 12 suite e relativi casi, identità e metadata di candidate/run/
evaluation, scope pack/misura, 49 casi passati, zero failed/blocked, doppia coverage al
100%, policy `SATISFIED`, readiness `READY_FOR_HUMAN_REVIEW` e assenza di finding o
violazioni. Tutti gli SHA-256 vengono rivalidati dai modelli e confrontati cross-
artifact. I timestamp degli artifact devono coincidere byte-per-byte con gli argomenti
e rispettare l'ordine causale; non avviene normalizzazione.

## Output e codici di uscita

Lo stdout di successo è un solo JSON UTF-8 canonico, bounded a 1 MiB incluso il newline
finale, senza BOM, NaN o Infinity e con esattamente queste chiavi:

```json
{
  "candidate": {},
  "policy": {},
  "policy_evaluation": {},
  "readiness": {},
  "test_report": {}
}
```

L'ordine mostrato è quello lessicografico della serializzazione; il significato
coincide con l'envelope richiesto da `packet` e non richiede trasformazioni.

- `0`: envelope completo emesso;
- `1`: argomenti, timestamp, path, Rule Pack, parsing o serializzazione invalidi;
- `2`: boundary upstream bloccato, outcome di tipo errato o binding divergente.

Su exit `1` o `2`, stdout è vuoto. Stderr contiene rispettivamente soltanto
`piemonte publication artifacts input error` o
`piemonte publication artifacts blocked`. Nessun dettaglio dell'eccezione attraversa
il boundary.

L'eccezione è una failure o short write del trasporto stdout: restituisce `1` senza
scrivere su stderr, così un eventuale prefisso JSON già accettato dalla pipe non viene
seguito da diagnostica. Il payload è preparato interamente come bytes UTF-8 e inviato
con una sola `buffer.write`; non dipende dalla console o dalla code page. Il newline
finale è deliberato e incluso nel golden. L'help implicito di `argparse` è disabilitato,
quindi nessun percorso alternativo può emettere testo su stdout.

La CLI non riceve JSON da stdin: controlli su BOM, duplicate key, trailing JSON e
JSON concatenato in ingresso non sono applicabili e non viene introdotto un parser
fittizio. UTF-8 strict, non-finite number e limite dimensionale sono invece applicati
alla serializzazione stdout; i loader e modelli consolidati mantengono i propri limiti
su path, inventario, documenti e cardinalità. Nessuna serializzazione dell'envelope
avviene prima che tutti i boundary e binding siano stati verificati.

La serializzazione di outcome non normalizzati è configurata con warning-as-error:
`model_construct`, tuple sostituite da liste, subclass e proprietà ostili falliscono
chiuso senza warning Pydantic pubblico. La lock viene acquisita prima di leggere i
boundary originali e il `finally` li ripristina sempre; invocazioni consecutive, anche
dopo un fallimento intermedio, non condividono artifact o wrapper.

## Storage operativo

Esempio Windows approvato, non hardcoded:

```text
C:\Users\lammi\Desktop\Projects\YepaResearch\AFOS_Governance_Artifacts\
  IT.PIE.VDPMI2026\
    0.2.1\
      approval-001\
```

La sequenza conservata è:

```text
01-publication-candidate.json
02-test-run-report.json
03-publication-policy.json
04-publication-policy-evaluation.json
05-publication-readiness-bundle.json
06-final-review-packet.json
07-automated-review-evidence.json
08-human-verification.md
09-human-approval-attestation.json
10-approval-outcome.json
```

La nuova CLI produce un envelope contenente insieme `01`-`05`. Il processo esterno
deve conservare anche l'envelope originale; può separare le cinque proiezioni senza
modificarne il significato e deve rivalidare ciascuna con il modello Pydantic
consolidato. `01`-`05` sono input, `06`-`09` intermedi e l'`ApprovalRecordV1` annidato
in `10` è l'output definitivo.

## Scrittura atomica su Windows

La CLI non esegue questi passaggi. Il chiamante operativo deve:

1. creare il file temporaneo nella stessa directory del nome definitivo;
2. catturare stdout come byte UTF-8, per esempio invocando Python con `-X utf8` tramite
   una redirezione binaria controllata;
3. verificare exit code prima di usare il temporaneo;
4. aprire i byte con UTF-8 strict e validare il JSON;
5. rivalidare i cinque valori con `PublicationReadinessBundleV0`,
   `PublicationCandidate`, `TestRunReport`, `PublicationPolicyV0` e
   `PublicationPolicyEvaluation`;
6. calcolare SHA-256 sui byte effettivamente conservati;
7. rinominare il temporaneo verso il nome definitivo sullo stesso volume;
8. verificare nuovamente file e digest dopo il rename.

In Windows PowerShell non va usato `Out-File`, perché la sua codifica dipende dalla
versione. Una forma controllata è una redirezione nativa dei byte prodotti da
`python -X utf8`, oppure un piccolo orchestratore che acquisisce `subprocess.stdout`
come bytes e usa `Path.write_bytes`. Il rename deve avvenire soltanto dopo tutte le
validazioni. Backup, ACL e audit della root esterna sono responsabilità del processo
operativo.

Una redirezione schematica, con tutti i placeholder sostituiti da valori espliciti, è:

```text
cmd.exe /d /s /c "python -X utf8 -m afos_api.rule_packs.piemonte_publication_artifacts_cli ARGOMENTI_ESPLICITI 1> UPSTREAM_ENVELOPE_TMP"
```

`UPSTREAM_ENVELOPE_TMP` deve essere nella directory `approval-001` e sullo stesso
volume del nome definitivo. Il chiamante deve controllare l'exit code prima di aprire
il file; quindi deve leggere i byte, rifiutare BOM, decodificare con UTF-8 strict,
rifiutare duplicate key, valori non finiti e contenuto trailing, verificare le cinque
chiavi esatte e applicare `model_validate_json` dei modelli elencati sopra. Soltanto
dopo SHA-256 e questa rivalidazione può effettuare il rename atomico. L'envelope
originale può essere conservato come `upstream-envelope.json`, accanto ai file
numerati `01`-`05` derivati da esso.

## Esecuzione governata successiva

Gli identificativi deliberati, non usati dalla nuova CLI, sono:

```text
IT.PIE.VDPMI2026.0.2.1.FINAL-REVIEW.001
IT.PIE.VDPMI2026.0.2.1.AUTOMATED-REVIEW-EVIDENCE.001
IT.PIE.VDPMI2026.0.2.1.HUMAN-APPROVAL-ATTESTATION.001
IT.PIE.VDPMI2026.0.2.1.HUMAN-APPROVAL-DECISION.001
IT.PIE.VDPMI2026.0.2.1.APPROVAL-RECORD.001
```

`prepared_by` e `recorded_by` sono
`YEPA_RESEARCH_GIANLUCA_LAMMINO`; il reviewer automatizzato è
`YEPA_RESEARCH_LLM_REVIEWER` e l'accountable publisher umano è
`YEPA_RESEARCH_GIANLUCA_LAMMINO`. `system_id`, `model_id` e tutti i timestamp
successivi devono essere forniti esplicitamente. Fixture e golden non attestano
decisioni reali.

Il decimo file conserva l'intero `ApprovalGovernanceOutcome`; soltanto un outcome
completato contiene il record definitivo `ApprovalRecordV1`. SHA-256 garantisce
integrità e binding, non firma o autenticità esterna. L'eventuale handoff a
`RulePackReleaseV1` resta una fase futura e separata.
