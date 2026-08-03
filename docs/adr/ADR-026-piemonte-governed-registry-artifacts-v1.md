# ADR-026: Piemonte Governed Registry Artifacts v1

## Stato

Accettato.

## Contesto

La release governata Piemonte `0.2.1` produce un `RulePackReleaseV1` e un
`ExecutableRulePackV1` integri, ma una release pubblicata non è automaticamente
registrata, attiva o distribuita. Il resolver governed richiede uno snapshot
`RulePackReleaseRegistryV1` server-controlled e non accetta scelte di release dal
client.

La registrazione reale contiene decisioni umane ulteriori: identità di entry e
registry, stato `ACTIVE|INACTIVE` e intervallo operativo. Questi valori non devono
essere derivati da clock, environment, naming delle directory o default.

## Decisione

Introduciamo la CLI stdout-only
`piemonte_governed_registry_artifacts_cli`. La CLI riceve path assoluti e tutti i
metadata deliberati, rivalida `approval-001`, il Rule Pack e `release-001`, esegue il
replay completo approval/release e costruisce una singola
`RulePackReleaseRegistryEntryV1` dentro un genesis
`RulePackReleaseRegistryV1` con esattamente una entry.

Lo snapshot è l'envelope operativo: contiene già entry, approval record, release ed
executable pack completi. Non introduciamo un `RegistrationOutcome`, perché il
contratto registry non lo prevede e un secondo envelope duplicherebbe la state
machine senza aggiungere autorità o provenienza.

La creazione dello snapshot resta distinta da:

- publication release, che autorizza gli artifact eseguibili ma non li attiva;
- custodia/registrazione esterna, svolta dal processo operativo autorizzato;
- deployment, che configura l'adapter server-controlled e riavvia il processo;
- risoluzione runtime, che seleziona una entry senza mutare lo snapshot.

`ACTIVE` e `INACTIVE` sono decisioni esplicite. L'intervallo
`[active_from, active_to]` è inclusivo; `active_from` non può precedere la data UTC
della release. Una entry inattiva conserva comunque l'intervallo ma non è
risolvibile.

Gli snapshot sono immutabili. Una modifica di entry, intervallo, activation status o
assurance produce un nuovo snapshot e nuovi digest. Un upgrade da
`HUMAN_CONFIRMED` a `DUAL_REVIEWED` richiede una nuova catena approval, release,
executable pack ed entry: la CLI non promuove né riscrive la catena corrente.

## Sicurezza e fiducia

Directory e file hanno inventory chiusa, limiti individuali/cumulativi, regular-file
e single-hard-link obbligatori, ancestor senza symlink/junction/reparse point e
lettura descriptor-based single-open. Restricted JSON vieta BOM, duplicate key,
valori non finiti e trailing content. I checksum manifest sono verificati prima del
replay.

La CLI non usa clock, random, environment, rete, database, subprocess o fixture e
non scrive file. Serializza soltanto dopo il completamento del preflight e scrive lo
snapshot con una singola operazione binaria su stdout.

SHA-256 domain-separated dimostra integrità e binding deterministico, non autenticità
esterna, identità degli attori, firma o trusted timestamp. Queste proprietà restano
responsabilità del processo di custodia e di futuri trust anchor espliciti.

## Conseguenze

Il genesis contiene una sola entry e può essere caricato dall'adapter v1, consegnato
dal provider governed, risolto con assurance minima `HUMAN_CONFIRMED` e usato
dall'API v2. La CLI non crea directory operative, non attiva servizi e non modifica
approval, release, Rule Pack o snapshot precedenti.

Ogni aggiunta futura avviene producendo esplicitamente un nuovo snapshot completo;
non esistono append, base registry impliciti o mutazioni in place. La composition root
configurata corrente non supporta un bootstrap esclusivamente v2: richiede anche il
path registry v0. Questa limitazione resta fuori dal perimetro PR27.
