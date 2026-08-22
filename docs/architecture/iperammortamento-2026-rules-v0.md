# Iperammortamento 2026 — modello di regole v0

## Decisione

Il Rule Pack `IT.NAT.IPERAMM2026` versione `0.3.0` traduce le 12 interpretazioni
`APPROVED` della baseline `LEGAL_BASELINE_2026-07-20` in 17 regole editoriali
atomiche. Le regole restano `DRAFT / UNVALIDATED / NOT_EXECUTABLE`: il candidate
runner ne consente esclusivamente la verifica deterministica in memoria. Non vengono
creati candidate persistiti, approval, release, registry o artifact di governance.

L'unità di valutazione è un singolo investimento. Un progetto misto deve essere
scomposto a monte; il modello non introduce collezioni, operatori specifici
Iperammortamento o routing esterno al contratto generico.

## Mapping normativo

| Interpretazione | Regola | Fact path | Predicato | Applicabilità |
|---|---|---|---|---|
| `SUBJ.001@0.1.0` | `SUBJ.001` | `applicant.business_income_holder_is_qualified` | `equals true` | sempre |
| `SUBJ.002@0.1.1` | `SUBJ.002.STRUCTURE` | `production_structure.definition_is_satisfied` | `equals true` | sempre |
| `SUBJ.002@0.1.1` | `SUBJ.002.ITALY` | `production_structure.is_located_in_italy` | `equals true` | sempre |
| `SUBJ.002@0.1.1` | `SUBJ.002.FER` | `investment.fer_siting_is_qualified` | `equals true` | ramo `FER` |
| `SUBJ.003@0.1.0` | `SUBJ.003.PROCEDURE` | `applicant.has_disqualifying_insolvency_procedure` | `equals false` | sempre |
| `SUBJ.003@0.1.0` | `SUBJ.003.PROCEEDING` | `applicant.has_disqualifying_insolvency_proceeding` | `equals false` | sempre |
| `SUBJ.004@0.1.0` | `SUBJ.004` | `applicant.has_applicable_interdictive_sanction_231` | `equals false` | sempre |
| `SUBJ.005@0.1.0` | `SUBJ.005` | `applicant.workplace_safety_compliance_is_qualified` | `equals true` | sempre |
| `SUBJ.006@0.1.1` | `SUBJ.006` | `applicant.worker_social_contribution_compliance_is_qualified` | `equals true` | sempre |
| `INV.001@0.1.0` | `INV.001` | `investment.asset_is_new` | `equals true` | sempre |
| `INV.002@0.1.0` | `INV.002` | `investment.asset_is_instrumental_to_business` | `equals true` | sempre |
| `INV.003@0.1.0` | `INV.003` | `investment.destination_to_italian_production_structure_is_qualified` | `equals true` | sempre |
| `INV.004@0.1.0` | `INV.004` | `investment.normative_branch` | `in` dei tre rami | sempre |
| `TIME.001@0.1.1` | `TIME.001.TUIR` | `investment.completion_qualification_method` | `equals TUIR_ARTICLE_109` | Allegati IV/V |
| `TIME.001@0.1.1` | `TIME.001.FER` | `investment.completion_qualification_method` | `equals FER_END_OF_WORKS` | ramo `FER` |
| `TIME.001@0.1.1` | `TIME.001.START` | `investment.qualified_completion_date` | `gte 2026-01-01` | sempre |
| `TIME.001@0.1.1` | `TIME.001.END` | `investment.qualified_completion_date` | `lte 2028-09-30` | sempre |

`INV.005` non genera regole: la soppressione del requisito di produzione UE/SEE è
assenza di un ostacolo, non un requisito positivo. Non esistono quindi fact path sul
paese di produzione, regole sempre vere o `PASS` autonomi.

## Routing e aggregazione

`investment.normative_branch` è insieme fatto qualificato, gate dell'allowlist e
sorgente dell'applicability. Un valore qualificato e univoco seleziona uno dei rami
`MATERIAL_ALLEGATO_IV`, `IMMATERIAL_ALLEGATO_V` o `FER`; un valore qualificato fuori
allowlist fa fallire il gate. Assenza, `null`, type mismatch o evidenza non qualificata
restano indeterminati. Evidenze qualificate discordanti producono `CONFLICT`. Una
regola di ramo inattivo produce `NOT_APPLICABLE / APPLICABILITY_NOT_MET`.

L'aggregatore generico conserva la precedenza: almeno un hard fail produce
`NOT_ELIGIBLE / HARD_FAIL_PRESENT`; in assenza di hard fail, ogni `UNKNOWN` o
`CONFLICT` produce `NOT_DETERMINABLE / UNRESOLVED_RULE_RESULTS`; tutte le regole
applicabili passate producono `ELIGIBLE / ALL_APPLICABLE_RULES_PASSED`.

## Evidenza qualificata

Requirement e applicability applicano policy separate quando la regola è
condizionale. Entrambe ammettono soltanto le coppie esatte:

- `DOCUMENT / HUMAN_VERIFIED`;
- `OFFICIAL_REGISTRY / HUMAN_VERIFIED`;
- `OFFICIAL_REGISTRY / REGISTRY_IMPORTED`.

Una `HUMAN_DECLARATION / HUMAN_DECLARED` non corroborata non può produrre `PASS`.
Anche una raccolta mista contenente una sola osservazione non qualificata fallisce
chiuso con `UNKNOWN / EVIDENCE_NOT_QUALIFIED`; l'osservazione non viene ignorata. Il
contratto conserva evidence ID, conflitti, missing, null e type mismatch. Il
comportamento legacy senza policy non viene modificato.

## Guardrail

- La definizione catastale descrive la struttura produttiva; non diventa un requisito
  assoluto di ubicazione del bene FER.
- La localizzazione FER resta un fatto separato dal legame investimento-struttura.
- Solo `investment.qualified_completion_date` alimenta gli estremi temporali; una data
  commerciale non la sostituisce.
- Un metodo temporale incompatibile con il ramo selezionato produce `FAIL`.
- L'origine extra UE/SEE non è ostativa e non è modellata.
- Il requisito contributivo riguarda soltanto contributi previdenziali e assistenziali
  a favore dei lavoratori; il DURC può essere evidenza, non amplia il requisito.
- L'assenza di evidenza sulla sicurezza produce `UNKNOWN`, non conformità presunta.
- Procedure e procedimenti concorsuali restano due fatti e due regole distinti.
- Un progetto misto deve essere scomposto per investimento prima del routing.

## Verifica

Le 17 suite dirette coprono per ogni regola `PASS`, `FAIL`, `MISSING_FACT`,
`EVIDENCE_NOT_QUALIFIED` ed `EVIDENCE_CONFLICT`. Le tre regole condizionali coprono
anche ramo inattivo, applicability assente, conflittuale e non qualificata. Routing,
date e metodi coprono i type mismatch pertinenti. La suite aggregata contiene 26 casi:
tre positivi di ramo, un hard fail isolato per ciascuna regola, missing isolati,
evidenza non qualificata e conflitti su branch e data.

I digest raw legano i byte dichiarati nel manifest; il semantic hash lega manifest e
regole compilate, incluse le policy. L'ordine delle coppie equivalenti è
canonicalizzato, mentre una modifica sostanziale della policy cambia entrambi i
digest del relativo artifact e il semantic hash del pack.
