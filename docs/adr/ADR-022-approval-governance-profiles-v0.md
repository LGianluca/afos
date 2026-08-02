# ADR-022 - Approval Governance Profiles v0

- Stato: Accepted
- Data: 2026-08-02

## Decisione

Il legacy `afos.human-approval-record/v0` assume sempre due attestazioni e non
rappresenta il processo realmente svolto da Yepa Research. AFOS introduce una
catena governed v1 parallela. Gli artifact v0 restano validator legacy: nessun
default, conversione, fallback, migrazione o reinterpretazione. Release e
registry v1 accettano esclusivamente approval e release v1.

| Profilo | HUMAN | AUTOMATED_SYSTEM | Assurance |
|---|---|---|---|
| `SINGLE_ACCOUNTABLE_PUBLISHER` | una `ACCOUNTABLE_PUBLISHER` | opzionale | `HUMAN_CONFIRMED` |
| `DUAL_HUMAN_REVIEW` | owner + reviewer con actor ID distinti | opzionale | `DUAL_REVIEWED` |
| `AUTOMATED_PROVISIONAL` | zero | almeno una evidence | `PROVISIONAL` |

L'ordinamento e' esplicito, mai lessicografico:
`PROVISIONAL = 0 < HUMAN_CONFIRMED = 1 < DUAL_REVIEWED = 2`.

Automated evidence e human attestation sono artifact separati. Un automated
system non assume responsabilita' editoriale. Una release provisional conserva
`approval_status=PROVISIONAL` e non viene rappresentata come `APPROVED`.

Una provisional puo' essere registrata e risolta solo da una richiesta
esplicitamente compatibile. `/v2/pre-eligibility/dossiers` richiede almeno
`HUMAN_CONFIRMED` e non effettua fallback. `/v1` resta legacy e deprecated.

Ogni entry del registry v1 incorpora l'`ApprovalRecordV1` upstream e ne lega
ID, digest, provenance, profilo, assurance e status alla release. Il file
adapter discrimina `schema_version` prima della validazione: il loader v0
accetta solo `afos.rule-pack-release-registry/v0`, quello v1 solo
`afos.rule-pack-release-registry/v1`. Schema assente, sconosciuto o
cross-versione e' rifiutato; non esiste un tentativo sul modello alternativo.
La configurazione v1 usa
`AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH`, separata dal path legacy.

L'upgrade da provisional produce nuove attestazioni, approval, release,
executable pack ed entry; nessun artifact viene modificato in place.

I builder Piemonte sono esclusivamente sintetici: reviewer
`YEPA_RESEARCH_LLM_REVIEWER` (`AUTOMATED_SYSTEM`) e responsabile
`YEPA_RESEARCH_GIANLUCA_LAMMINO` (`HUMAN`, `ACCOUNTABLE_PUBLISHER`), profilo
single publisher e assurance human confirmed. Non viene generato alcun artifact
reale e il record set `.002` resta invariato.

Gli hash provano integrita' e binding degli ID, non l'identita' reale o
l'indipendenza organizzativa delle persone. Profilo, assurance e status sono
hash-relevant fino a runtime, evaluation, dossier, Markdown e API.
