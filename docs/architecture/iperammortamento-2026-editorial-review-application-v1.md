# Iperammortamento 2026 — editorial review application v1

## Scopo e autorizzazione

Questo documento registra l'applicazione deliberata della review editoriale al Rule
Pack `IT.NAT.IPERAMM2026`. L'accountable human actor
`YEPA_RESEARCH_GIANLUCA_LAMMINO` ha autorizzato esplicitamente l'applicazione
dell'application plan con hash
`826ec0808f5d28fa490fd3d9f40f44ecc7209bbeed90cd438d398eca716bed2d` e target
`0.2.3`.

L'autorizzazione copre esclusivamente il passaggio del pack da `0.2.2` a `0.2.3` e
le dodici transizioni descritte dal piano. Non autorizza regole, test vector,
compiled rule, release, approval di pubblicazione o registry entry.

## Catena di governance

### Review packet

- packet ID:
  `IT.NAT.IPERAMM2026.0.2.2.EDITORIAL-INTERPRETATION-REVIEW-PACKET.002`;
- packet SHA-256 interno:
  `9d8dfb824f36592c792fcd890eb62ba825cd5b91561989dfef7419d3a3c05d89`;
- file SHA-256:
  `1420253ebf899dbdf39b6f9020447d91096fd91582b55e57d87f42b371a1d063`;
- prepared at: `2026-08-11T12:52:48Z`.

### Record set

- record set ID:
  `IT.NAT.IPERAMM2026.0.2.2.EDITORIAL-INTERPRETATION-REVIEW-RECORD-SET.002`;
- record set SHA-256 interno:
  `1ec0f2307d09c57a8aafd3af3a05192210cc119dc6dbc8133dd6c06efda02b8d`;
- file SHA-256:
  `9991cde70f76e9e1c5811a89b5f26d58c37244bfb548c939650dfcb54820491a`;
- reviewed at: `2026-08-11T13:15:18Z`;
- recorded at: `2026-08-11T13:18:33Z`;
- esiti: `12 APPROVED`, `0 CHANGES_REQUESTED`, `0 REJECTED`.

Il reviewer è l'attore automatizzato `YEPA_RESEARCH_LLM_REVIEWER`, piattaforma
`OPENAI`, modello attestato `gpt-5.6-sol`. Il reviewer è distinto dall'autore delle
interpretazioni, `YEPA_RESEARCH_GIANLUCA_LAMMINO`.

### Application plan

- plan ID:
  `IT.NAT.IPERAMM2026.0.2.2.EDITORIAL-INTERPRETATION-REVIEW-APPLICATION-PLAN.002`;
- application plan SHA-256 interno:
  `826ec0808f5d28fa490fd3d9f40f44ecc7209bbeed90cd438d398eca716bed2d`;
- file SHA-256:
  `a170f277d3e1f043d8fa72f9f45a09439f9757b88e7108857415366623d228a8`;
- planned at: `2026-08-11T13:29:11Z`;
- planned by: `YEPA_RESEARCH_GIANLUCA_LAMMINO`;
- stato autorizzato: `READY_FOR_DELIBERATE_APPLICATION`.

Gli artifact `00`–`04` sono conservati fuori dal repository Git nella directory di
governance autorizzata. Il repository non contiene copie integrali degli artifact.

## Matrice delle transizioni applicate

| Interpretazione | Versione | Stato | Reviewer | Decision record ID |
|---|---|---|---|---|
| `INV.001` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `4f000e995d5ef88c9244090a851585569481224eee0a49ed689b8458364146d1` |
| `INV.002` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `35db2bc41a10a09d0274ea08f6c5fcbf2ae3a15b1264cc9c6bd6f06750fd1de4` |
| `INV.003` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `68859ac42fec0b9f95f66e16fc4218a972dc83bc6cfa46d110c87020333a3f5d` |
| `INV.004` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `abe995fdfbf79235bf4ab256e8d656253de27dfeea2d180f43d09865b0b8be0a` |
| `INV.005` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `bd9dc5bdfa9a6834680ae49f6632f73dad0aa031df553d6273ba09d67b9420e0` |
| `SUBJ.001` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `d7c59f28ff12840b0243fae1b0c38d96a46af3d43463ca03a7db4ffd0a946958` |
| `SUBJ.002` | `0.1.1` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `79618f1b32b3124a0608b05d25d534b24e2574bfbe1e175ff23b0a77956d2121` |
| `SUBJ.003` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `5cf6ebab84cf9c60b6d7ab5876169aeea1ee1b8fce20477da753b335ee8fcbcb` |
| `SUBJ.004` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `2f3ff39adec3b136fa4f6b68f6b702ac20548d308c5569a75af41b9b21ba179e` |
| `SUBJ.005` | `0.1.0` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `42a3c4acde2f484507a3d19810bebff8f727fc45119092cbfdd1b3f6bf8af9e0` |
| `SUBJ.006` | `0.1.1` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `0264e7912edd4931bedb787675d4c3156a84056f2c05028ba4a2e3daafcbfd4c` |
| `TIME.001` | `0.1.1` | `DRAFT` → `APPROVED` | `YEPA_RESEARCH_LLM_REVIEWER` | `c1cfb2de6b2cf54f0dda4b734abc846f6de25de8ef816643aef207dbba3a11c6` |

Ogni decision record ID coincide con il SHA-256 della decisione corrispondente ed è
univoco nel catalogo.

## Versione e hash del Rule Pack

| Stato | Pack version | Manifest raw SHA-256 | Pack semantic SHA-256 |
|---|---|---|---|
| Prima dell'applicazione | `0.2.2` | `666f66d082306576496e50d2065778736a944d568282319f2600e426ca3e8ebd` | `863035ac53bf76c94a962514d7dbb3c9f66e25dcdc3133643748a87fe0b06dd4` |
| Dopo l'applicazione | `0.2.3` | `dc17f76c079a3f3978bd1ea3c0dcd548a23f1277c5f387000a8c517777ed9c35` | `57658b539aa42e5aa3270083ec0015e23f6d779ad00b9f56c3dc688de875c680` |

## Invarianti preservate

- `pack_id`, `measure_id` e `measure_version`;
- periodo di efficacia, giurisdizione, locale, owner e binding level;
- otto fonti normative, URI, versioni, metadata e digest;
- ordine, ID, versione, titolo, rationale, autore, source reference e locator di
  ciascuna interpretazione;
- assenza di rule file, test vector e compiled rule;
- pack ancora `DRAFT / UNVALIDATED / NOT_EXECUTABLE`, non pubblicabile e non
  eseguibile.

Il cambiamento semantico è limitato a `pack_version` e, per ogni interpretazione, a
`status`, `reviewed_by` e `decision_record_id`.

## Limiti e passaggio successivo

Gli hash content-addressed e il binding tra packet, decisioni, record set, piano e
manifest dimostrano coerenza e integrità secondo i contratti AFOS. Non equivalgono a
una firma digitale, a un'identità crittografica del reviewer o a un trusted timestamp.
I timestamp registrano la sequenza deliberata ma non costituiscono marcatura temporale
qualificata.

Il prossimo passaggio è la modellazione deterministica delle regole e dei test vector,
con nuova revisione e verifiche dedicate. Questa applicazione non autorizza né anticipa
tale modellazione.
