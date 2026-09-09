# PR74: consultazione della prova eseguita e revisione

Stato autoritativo: [checkpoint consolidato](../agent/checkpoint-pr74-session-close-20260908.md).
La prova live e stata eseguita. PR aperta per revisione, non approvata e non
pronta al merge per il solo successo tecnico. Servizi locali lasciati attivi.
Questo runbook sostituisce i precedenti piani di grant, nuovo invio e retry.

## Consultazione senza generazione

1. Aprire la conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea` nel progetto
   `0f4adc34-d8c6-4c78-b8f4-8831d7a654e0` su localhost:3000.
2. La risposta di approfondimento del quarto turno e gia persistita:
   `ad2a0786-b8d1-4739-93a9-8ca6872f3d2f`, sequenza 7.
3. La checklist e l'ultima risposta, sequenza 9:
   `2631eeed-b355-45e7-9945-9206bc7318ac`, turno
   `46797f9f-c188-4e86-a6f0-d0f693a4994b`, SUCCEEDED con un tentativo.
   Cercare con Ctrl+F "Ecco la checklist breve" nella cronologia prima dei report.
   Il Markdown e attualmente mostrato come testo, non come tabella HTML.
4. Aggiorna cronologia e stato, reload e riapertura sono letture: gia verificati
   stesso ID/testo/hash, nove messaggi univoci e nessun consumo aggiuntivo.
   Non reinviare messaggi, premere retry, resettare turni o applicare grant.
5. Saldo 0 OR / 0 Exa / 0 ricerche, tre chiamate OR riconciliate con prenotazioni
   e osservazioni; nessuna prenotazione/elaborazione attiva. Il blocco UI e
   corretto. Il terzo turno storico esaurito resta preservato.

## Materiale per la revisione

- CI SUCCESS sul commit `9437c8807e2c7d56bf422f42cbe76a0203a21ca7`, run
  [34333334322](https://github.com/LGianluca/afos/actions/runs/34333334322).
  La successiva head documentale va distinta; nessuna nuova lettura CI qui.
- Il checkpoint documenta primo output troncato a 1500, sola configurazione
  privata a 2000, retry completo, checklist riuscita, persistenza e reload.
- Contesto verificato per ciascun tentativo: s1/s2 nell'approfondimento;
  s1/s3 nella checklist, s2 senza passaggi. La precedente risposta assistant
  era inclusa nella checklist. Omissioni e hash conservati nell'audit.
- Limiti da valutare: correzione semantica incompleta su ordine cronologico /
  esaurimento, formulazione del 30% consulenza+formazione, Markdown testuale.
  Successo tecnico distinto dalla correttezza/completezza del contenuto.
- Prima del merge restano decisione di revisione umana, CI richiesta sull'HEAD
  consegnato e autorizzazione esplicita. Nessun nuovo test live, grant o invio
  pianificato da questo runbook; nessun arresto servizi o deploy autorizzato.
