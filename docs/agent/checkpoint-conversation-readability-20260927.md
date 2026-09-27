# Ripresa AFOS: leggibilità della conversazione

Aggiornamento operativo: la PR #75 è stata aperta, attivando una CI fallita prima
degli step. L'utente richiede ora di non avviare altri test o CI. Il flusso corrente
è nel [checkpoint successivo](checkpoint-research-focus-20260927.md); i controlli
riportati sotto descrivono solo il lavoro storico sulla leggibilità.

Data: 27 settembre 2026. Branch candidato: `feat/conversation-readability-v1`.
Base remota: `f827cfcd5272411c46ccf0c5957de719531740b0`, merge #74 del 9 settembre.
Stato: implementazione pronta per revisione; integrazione e deploy non eseguiti.

## Stato verificato prima delle modifiche

- Conversazioni persistenti (#71), LLM (#72), ricerca (#73) e OpenRouter con
  approfondimento delle fonti salvate (#74) sono già integrati in main.
- CI della sola baseline: [34343787262](https://github.com/LGianluca/afos/actions/runs/34343787262),
  API e web riuscite. Non è una verifica del nuovo candidato.
- `dev` è indietro di 89 commit senza commit esclusivi; i vecchi branch applicativi
  non sono la base della ripresa. #70 riguarda fixture e segue un percorso separato.
- Il commit documentale `585e886` rimane su `feat/opportunity-research-v0`.
- Repository letto tramite GitHub e snapshot del frontend preparato in un ambiente
  separato. Working tree del PC/VPS, database, processi e credenziali non consultati.

## Modifiche del candidato

- Solo i messaggi assistant vengono resi come Markdown: paragrafi, enfasi, titoli,
  liste, citazioni, codice e tabelle GFM. Messaggi utente/tool restano testo letterale.
- Le tabelle hanno un contenitore scorrevole da tastiera e celle con intestazioni.
  Gli stili contengono tabelle e blocchi di codice nella bolla su schermi stretti.
- Link esterni solo HTTPS senza credenziali o caratteri di controllo; apertura
  con `noopener noreferrer`. Destinazioni non supportate restano testo.
- HTML incorporato ignorato; immagini Markdown mostrate come testo alternativo,
  senza caricare risorse remote. Nessun HTML generato iniettato nel DOM.
- Le citazioni dei report aprono la fonte e l'estratto già salvati, portando il
  focus all'estratto. Gli ID delle fonti esistenti restano validi. Se l'anchor non
  esiste, il collegamento si limita alla fonte; se manca la fonte, resta testo.
- README e roadmap allineati al repository; note aggiunte ai documenti storici #74
  senza rimuovere evidenze, limiti semantici o configurazioni della prova.

Questa modifica non interpreta gli identificativi `s1` scritti liberamente dalla
chat come prove verificate. Rende navigabili i link Markdown HTTPS e le citazioni
strutturate già presenti nei report. Selezione del report/bando, priorità delle fonti
e fedeltà semantica delle risposte sono blocchi successivi.

## Dipendenze e motivazione

Aggiunte esatte: `react-markdown@10.1.0` e `remark-gfm@4.0.1`, con lockfile.
Il primo converte Markdown in elementi React senza `dangerouslySetInnerHTML`;
il secondo fornisce il parser per tabelle ed elenchi GFM. La scelta evita un parser
artigianale e resta confinata alla presentazione frontend. Nessuna nuova dipendenza
API, migrazione o modifica dei contratti. Le versioni delle dipendenze preesistenti
sono conservate; il lockfile aggiunge il grafo delle due nuove librerie.

## Verifiche e flusso concordato

Eseguiti sul candidato locale:

- `npm run test:message-content`: passato. Rendering statico del componente reale
  con formattazione annidata, tabelle, link, HTML/immagini inattivi, Markdown
  incompleto e rilettura dello stesso testo. Nessun backend/provider/browser.
- `npm run typecheck`: passato sul frontend.
- Compilazione Sass del modulo della conversazione: passata.
- `git diff --check`: passato; revisione del diff e delle dipendenze.

La verifica del renderer è inclusa all'inizio di `test:conversations`, così la CI
web esistente la esegue anche in futuro. Il test browser esistente verifica inoltre
apertura e focus dell'estratto citato senza nuova generazione; questa estensione
non è stata eseguita localmente.

Per indicazione dell'utente non sono state eseguite suite complete API/web, build,
browser suite, prove provider live o nuovi smoke. Nessuna chiamata LLM/Exa.
La CI automatica partirà all'apertura della PR sul candidato consolidato. Il suo
esito va letto sull'HEAD della PR; nessun rilancio manuale o duplicazione locale.
La CI verde della baseline non viene attribuita al candidato. Merge e deploy
richiedono autorizzazione esplicita; nessuna operazione sul VPS è inclusa.

## Prossimi blocchi proposti

1. Scelta esplicita del report/opportunità da approfondire e contesto pertinente.
2. Risposte strutturate ancorate alle evidenze per requisiti, date e importi.
3. Dati confermati e collegamento al Rule Engine esistente.
4. Dossier collegato alla conversazione, allo snapshot e alla revisione umana.
