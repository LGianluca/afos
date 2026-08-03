# ADR-024: Piemonte Governed Approval Artifacts v1

## Stato

Accettato.

## Contesto

Il workflow Piemonte consolidato richiede che `packet` riceva insieme readiness,
candidate, test report, publication policy e policy evaluation. Il boundary di
readiness costruisce questi artifact realmente e una sola volta, ma la CLI precedente
esponeva soltanto il readiness bundle. Ricostruirli separatamente avrebbe duplicato
l'esecuzione e reso meno chiara la provenienza dell'input operativo.

Codice versionato e record operativo hanno responsabilità differenti. Il repository
conserva contratti, CLI, test e documentazione riproducibili; non è il sistema di
custodia delle decisioni reali. Evidence, attestazioni e approval incorporano identità,
timestamp e decisioni operative che non devono essere confuse con fixture o golden.

## Decisione

Introduciamo `piemonte_publication_artifacts_cli`, un adapter stdout-only che esegue il
boundary pubblico di readiness una volta, cattura gli esiti pubblici candidate, runner,
policy ed evaluator prodotti durante quella stessa esecuzione, li rivalida con exact
type e round-trip JSON e, soltanto con readiness `READY_FOR_HUMAN_REVIEW`, emette un
envelope canonico direttamente accettabile da `packet`.

La cattura intercetta soltanto i quattro boundary pubblici già usati dal workflow. Una
lock copre acquisizione degli originali, installazione dei wrapper, esecuzione e restore;
un `finally` ripristina sempre lo stato anche dopo eccezioni o ritorni bloccati. Gli
artifact catturati sono rivalidati prima di essere restituiti al workflow e non vengono
ricostruiti invocando nuovamente candidate, runner, policy o evaluator.

L'envelope applica inoltre un controllo autonomo sulla catena: identità pack/misura,
metadata, causalità, cataloghi source/rule/suite/test case, candidate/report/evaluation,
policy scope, digest, conteggi, coverage, status e finding devono coincidere. Un set di
artifact localmente valido ma appartenente a un'altra esecuzione è bloccato.

La CLI non legge stdin, clock, random, environment o database e non scrive file. Tutti
gli ID, actor e timestamp upstream sono argomenti espliciti. Un input strutturalmente
invalido termina con exit `1`; un workflow upstream valido ma bloccato termina con exit
`2`. In entrambi i casi stdout resta vuoto e stderr contiene soltanto un messaggio
statico.

Il JSON completo, incluso il newline finale deliberato, viene costruito e limitato a
1 MiB in memoria, codificato esplicitamente UTF-8 e consegnato con una sola chiamata
binaria a stdout. Una failure o short write di stdout restituisce exit `1` senza
aggiungere diagnostica, perché il trasporto potrebbe avere già accettato un prefisso.
L'atomicità persistente resta responsabilità del chiamante tramite temporaneo e rename.

Gli artifact reali restano fuori Git. La root operativa Windows approvata è un esempio
di configurazione del chiamante, mai un valore hardcoded:

```text
C:\Users\lammi\Desktop\Projects\YepaResearch\AFOS_Governance_Artifacts
```

La gerarchia è `IT.PIE.VDPMI2026/0.2.1/approval-001/`. Il processo esterno conserva
l'envelope originale e può separare gli artifact con il seguente ordine:

```text
01 publication candidate
02 test run report
03 publication policy
04 policy evaluation
05 readiness bundle
06 final review packet
07 automated review evidence
08 human verification rendering
09 human approval attestation
10 approval outcome
```

I primi cinque sono input operativi di `packet`; packet, evidence, rendering e
attestation sono intermedi governati. L'`ApprovalRecordV1` annidato nel decimo
`ApprovalGovernanceOutcome` è il record definitivo per il futuro handoff a
`RulePackReleaseV1`. L'envelope outcome resta il contenitore di trasporto e audit.

## Persistenza e integrità

La scrittura appartiene al chiamante e deve avvenire nella directory finale, sullo
stesso filesystem: stdout va prima in un file temporaneo, poi il JSON viene validato,
ne viene calcolato SHA-256 e infine il file viene rinominato atomicamente. Un errore non
deve lasciare un nome definitivo o artifact parziali. Ogni passaggio successivo deve
ricalcolare e confrontare gli hash dei propri input e output.

La root richiede controllo degli accessi, backup verificati, retention e audit coerenti
con il valore dei record. SHA-256 prova integrità e binding, non identità, firma,
timestamp trusted o autenticità crittografica esterna. Un futuro requisito di
autenticità richiederà una decisione separata.

Fixture, ID, timestamp, model ID e digest golden dei test non sono artifact reali e non
possono essere copiati nel processo operativo. Anche i cinque identificativi governance
approvati restano input espliciti dei passaggi successivi: questa CLI non li usa e non
produce evidence, attestazioni, approval, release o registry.

## Conseguenze

Il Rule Pack `IT.PIE.VDPMI2026` `0.2.1`, il record set `.002`, modelli, hash e boundary
governance restano invariati. Non viene introdotta alcuna dipendenza. La separazione
fra repository e custodia operativa evita che un commit o un golden sintetico venga
interpretato come decisione reale, lasciando esplicito il futuro handoff alla release.
