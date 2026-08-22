# ADR-043: Backend Persistence Boundary

- Stato: Accepted
- Data: 2026-08-20
- Ambito: PR51 logica

> Current-path note (ADR-051): references below describe the historical PR51
> layout. The neutral application boundary now lives in `app.services`; the
> persistence and database packages retain their original responsibilities.

## Contesto

La baseline post-PR50 contiene già la foundation PostgreSQL, SQLAlchemy e Alembic
di ADR-029 e le tabelle auth approvate da ADR-030. Il codice transazionale viveva
però nello stesso modulo dell'adapter SQLAlchemy, la lettura dell'environment non
aveva un oggetto di configurazione esplicito e le due entity ORM convivevano in
`app.models` con gli artifact deterministici.

PR51 deve stabilire un boundary riusabile da servizi applicativi futuri senza
modificare API, schema database o Public Artifact Contract PR46-PR50.

## Decisione

La direzione delle dipendenze è:

```text
HTTP/API -> Application -> app.persistence <- app.db (SQLAlchemy/PostgreSQL)
```

`app.persistence` è il port version-neutral. Espone soltanto il protocollo minimo
`UnitOfWork`, la factory, il transaction scope e una tassonomia di errori priva di
semantica HTTP. Non importa FastAPI, SQLAlchemy, driver, moduli API o adapter.

`app.db` è l'adapter infrastrutturale esistente. `app.db.config` è l'unico boundary
runtime che legge `AFOS_DATABASE_URL`; produce `PersistenceSettings` frozen e con
URL escluso dal `repr`. La validazione accetta soltanto PostgreSQL sincrono con
psycopg, normalizza la forma bare e fallisce chiuso con messaggi statici. I test
passano mapping espliciti e non dipendono dall'environment del processo.

Engine, session factory e unit of work sono creati solo da chiamate esplicite.
Nessun import legge l'environment, crea engine, apre connessioni o esegue migration.
L'engine resta lazy. La session factory imposta `close_resets_only=False`: dopo il
close la stessa istanza non può acquisire connessioni, avviare transazioni o essere
riutilizzata dal consumer.

`acquire_session()` è il punto concreto di acquisizione dell'adapter. Una
`SQLAlchemyError` sollevata dalla factory prima che una sessione sia restituita è
mappata una volta in `PersistenceUnavailableError` con messaggio statico e senza
cause sensibili. Control exception ed errori non SQLAlchemy propagano invariati.
Non vengono tentati rollback o close quando l'acquisizione non ha prodotto una
risorsa e non esiste retry.

Il transaction scope:

1. acquisisce una nuova unit of work dalla factory una sola volta;
2. consegna la stessa unit of work all'operazione;
3. esegue un solo commit sul percorso nominale;
4. su qualsiasi `BaseException`, incluso un errore di commit, tenta rollback;
5. chiude esattamente una volta;
6. propaga l'errore originale senza retry e senza convertirlo in errore generico;
7. se rollback o close falliscono durante la gestione di un errore originale,
   aggiunge soltanto note statiche e conserva l'errore originale.

Una failure di close dopo un commit riuscito resta osservabile. Il boundary non
esegue retry impliciti. Più repository potranno condividere la stessa unit of work
concreta, ma PR51 non introduce repository privi di consumer.

Se commit, rollback e close falliscono nello stesso scope, ogni operazione è
invocata una sola volta, il commit error resta l'eccezione primaria e le due failure
di cleanup restano osservabili mediante note statiche prive di dettagli
infrastrutturali.

La tassonomia comprende `PersistenceError`,
`PersistenceConfigurationError`, `PersistenceInitializationError` e
`PersistenceUnavailableError`. Sono errori infrastrutturali version-neutral,
senza status code HTTP e con messaggi adapter statici. Il mapping trasporto sarà
responsabilità di PR52. Le control exception sollevate dal codice applicativo non
sono mappate.

In PR51 `PersistenceUnavailableError` copre esclusivamente una `SQLAlchemyError`
della factory durante `acquire_session()`. Non copre automaticamente query o
operation failure future: il mapping sarà esteso insieme a repository concreti.

Le sole entity SQLAlchemy `User` e `PasswordCredential` sono record
infrastrutturali e vivono in `app.db.models`. `app.models` conserva modelli di
dominio e artifact pubblici. Timestamp, primary key e altri metadati di riga non
vengono aggiunti agli artifact deterministici.

I precedenti path `app.models.user` e `app.models.password_credential` erano
interni, non appartengono al Public Artifact Contract e sono rimossi
deliberatamente senza compatibility shim. Tutti i consumer interni devono usare
`app.db.models`; reintrodurre shim riporterebbe ORM nel package deterministico.

Alembic resta il solo migration boundary. Le revisioni `20260810_0001` e
`20260810_0002` sono append-only; PR51 non aggiunge tabelle e quindi non crea una
migrazione decorativa. Le revisioni future importeranno esplicitamente i record
ORM necessari in `alembic/env.py`, useranno il metadata e la naming convention
consolidati, e non useranno `create_all()`.

## Public Artifact Contract

I modelli, i campi e la semantica PR46-PR50 restano invariati. Restano invariati
canonicalizzazione JSON UTF-8, domain separation, SHA-256, content ID, evaluation
ID, golden, reason code, ordinamenti, cardinalità e CLI pubbliche. La lineage resta:

```text
Evidence Snapshot -> projection(as_of) -> FactSet/exclusions -> RuleResult
-> aggregate -> eligibility -> completeness -> evaluation ID -> snapshot SHA
```

Una persistenza futura conserverà gli artifact senza trasformarli in ORM entity e
senza inserire chiavi o timestamp database nei loro payload. Gli envelope e record
tecnici resteranno separati.

## Alternative considerate

- Conservare tutto in `app.db.session`: respinto perché rende il contratto
  transazionale dipendente dall'adapter.
- Spostare tutti i modelli in `app.db.models`: respinto perché confonderebbe
  artifact deterministici e record ORM.
- Introdurre repository generici o tabelle evaluation: respinto perché non esiste
  ancora un consumer approvato.
- Importare il refactor backend o lo stack frontend wholesale: respinto perché
  includerebbe PR52-PR59, auth runtime e Docker fuori scope.

## Conseguenze

Il port può essere testato con un adapter in-memory transaction-only; tale adapter
non è un database di produzione. SQLAlchemy soddisfa strutturalmente il protocollo
senza contaminare il port. La collocazione dei due record auth cambia, mentre nomi
di tabella, colonne, constraint, metadata e migration rimangono invariati.

## Rinviato

- PR52: mapping errori persistence verso contratti HTTP versionati e composition
  root API.
- PR53: Docker runtime, PostgreSQL locale, migration container, health/readiness e
  lifecycle applicativo dell'engine.
- PR54: evoluzione della persistenza authentication.
- Tranche successive: organization, workspace, tenant authorization, Project,
  evidence, governed evaluation, billing e cost ledger.
