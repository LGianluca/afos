# Backend Persistence Boundary v1

## Package e responsabilità

| Package | Responsabilità | Dipendenze vietate |
| --- | --- | --- |
| `app.persistence` | Port Unit of Work ed errori persistence neutrali | FastAPI, API versionate, SQLAlchemy, psycopg, `app.db` |
| `app.db.config` | Environment e validazione della configurazione PostgreSQL | FastAPI, modelli deterministici |
| `app.db.session` | Engine/session factory e adapter del port | Router e schemi HTTP |
| `app.db.models` | Soli record ORM approvati | Router e schemi HTTP |
| `app.models`, `app.rule_packs`, `app.rules` | Contratti e logica deterministica | ORM, driver, database, HTTP |
| `alembic` | Revisioni append-only e metadata migration | Avvio server, `create_all()` |

Il port non espone `Session`, `Engine`, query o status code. Un repository concreto
futuro potrà usare la sessione SQLAlchemy della stessa unit of work; l'application
layer dipenderà dal relativo port, mai dal tipo concreto.

## Sequenza nominale

```text
factory() -> acquire UoW -> application operation -> commit -> close
```

Factory, commit e close sono invocati una volta. Non esiste retry implicito. Ogni
scope acquisisce una nuova unit of work e non condivide stato mutabile con altri
scope. La session factory SQLAlchemy usa `close_resets_only=False`; una sessione
uscita dallo scope è definitivamente chiusa e non può essere riutilizzata.

## Sequenza su eccezione

```text
factory() -> acquire UoW -> application/commit error -> rollback -> close
                                                    -> re-raise original
```

`KeyboardInterrupt`, `SystemExit`, `MemoryError` e altre control exception seguono
lo stesso cleanup e sono ripropagate senza mapping. Un errore di rollback o close
durante il cleanup non sostituisce l'errore originale; viene annotato con testo
statico. Se il solo close fallisce dopo commit, la failure viene propagata.

Se commit, rollback e close falliscono, il commit error resta primario; rollback e
close sono tentati una sola volta e le relative failure sono rappresentate da due
note statiche. Nessun dettaglio dell'eccezione infrastrutturale entra nelle note.

Se la factory fallisce prima di restituire una risorsa, non esistono rollback o
close da eseguire. `acquire_session()` mappa soltanto `SQLAlchemyError` in
`PersistenceUnavailableError`; control exception ed errori non SQLAlchemy non sono
riclassificati e non esiste retry.

## Configuration e lifecycle

`persistence_settings_from_env()` legge una sola volta `AFOS_DATABASE_URL`, non
consulta alias e non ha default. I test forniscono un mapping esplicito. Il valore
validato è escluso dal `repr`. `create_engine_from_url()` rivalida il valore prima
di creare un engine lazy. Connessioni e sessioni sono acquisite solo durante
invocazioni esplicite; gli import sono side-effect free.

PR53 aggiungerà il composition lifecycle: costruzione dell'engine allo startup,
dispose allo shutdown, readiness che distingue processo vivo da database pronto,
PostgreSQL e migration container locali. Questi concern non appartengono al port.

Il mapping di indisponibilità attuale termina alla factory/acquisizione della
sessione. Query e repository operation failure non vengono automaticamente
mappate; saranno classificate quando esisteranno repository concreti.

## Migration boundary

La catena Alembic esistente è già reale e ripetibile, quindi PR51 non aggiunge una
revision vuota. Ogni tabella futura richiede un contratto approvato, record ORM e
nuova revision append-only. La naming convention è quella di `app.db.base`; i check
constraint devono avere nomi semantici espliciti.

## Artifact persistibili

Gli artifact PR46-PR50 sono valori pubblici immutable e content-addressed. Una
futura implementazione dovrà serializzarli senza modificare payload, ordine, hash o
identità. Row ID, timestamp di inserimento, tenant/workspace key, optimistic version
e altri metadata apparterranno a un record/envelope infrastrutturale separato.

`app.models.user` e `app.models.password_credential` erano import path interni e
sono rimossi deliberatamente. Non esistono compatibility shim: i consumer interni
importano i record da `app.db.models`, evitando dipendenze ORM nel domain.

## Estensioni previste

- PR52 comporrà il port nell'application layer e definirà mapping HTTP versionati.
- PR53 possiederà runtime locale, startup/shutdown e health/readiness.
- PR54 aggiungerà record/repository auth senza spostare semantica HTTP nel layer DB.
- Repository organization, workspace, Project, evidence ed evaluation saranno
  aggiunti solo insieme al rispettivo consumer e potranno partecipare alla stessa
  unit of work.

## Audit automatici

I test AST verificano che il port non importi adapter/HTTP, che i moduli
deterministici non importino ORM/database/HTTP e che `v1` e `v2` non si importino a
vicenda. Un processo isolato rende ostili environment ed engine factory durante gli
import per intercettare inizializzazione database a import time.
