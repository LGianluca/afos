# PR74: prova manuale finale su fonti salvate

Preparazione: nessuna inferenza, retry, invio o grant. Il saldo deve essere
letto dal ledger attivo, non dal grant originario. Non ripetere suite gia
passate. Il [checkpoint candidato](../agent/checkpoint-pr74-conversation-candidate.md)
documenta diagnosi, limiti e correzioni.

## Percorso concreto

1. Aprire la conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea` nel progetto
   `0f4adc34-d8c6-4c78-b8f4-8831d7a654e0` su http://localhost:3000.
2. Il terzo turno ha tre tentativi esauriti: non riaprirlo e non premere retry
   su altri turni. I report del primo e secondo turno restano consultabili.
3. Selezionare **Conversazione · approfondisci le fonti salvate**. Questa
   modalita usa l'ultimo report, inclusi i suoi estratti conservati; non avvia
   Exa o acquisizioni. Il budget richiesto e 1 POST OpenRouter.
4. Con saldo zero l'invio e disabilitato. Solo dopo autorizzazione separata
   registrare una sola volta +1 OR / +0 Exa / +0 ricerche, preservando lo
   storico e il budget monetario operativo autorizzato. Zero retry automatici.
   Aggiorna cronologia e stato rilegge il saldo senza consumarlo.
5. L'utente invia una sola volta:

   > Riprendi la mia domanda precedente sul Voucher digitalizzazione PMI 2026
   > usando le fonti salvate. Distingui documenti, tempi, intensita e informazioni
   > non disponibili.

6. Attendere l'esito senza inviare di nuovo o ritentare. Una risposta che
   dichiara bando integrale/allegati non acquisiti e corretta rispetto ai limiti.
   Non richiedere la copertura di contenuti indisponibili per chiudere la prova.

## Controllo successivo al gesto utente

- Nuovo messaggio una sola volta, nuovo turno conversation, primo tentativo;
  risposta assistant pubblicata una sola volta con legame al turno/tentativo.
- Audit saved_research: turno del report, hash report/proiezione/sorgenti,
  anchor incluse e omissioni. Una chiamata fase conversation, nessuna discovery
  o reader. Non mostrare prompt o credenziali nei log.
- Riapertura GET: stessa risposta e stessi report, nessuna chiamata provider.
  Scroll e bozza devono restare usabili. Il browser di verifica e separato
  dalla sessione dell'utente; non cancellare bozze o cookie dell'utente.
- Ledger: una sola nuova prenotazione OR con osservazione se disponibile;
  Exa e ricerche invariati. Nessun rimborso, reset o quarto tentativo storico.
- Se fallisce, conservare e diagnosticare il blocco; non dichiarare la PR
  conclusa e non avviare autonomamente un altro tentativo.

## Pubblicazione e arresto

Pubblicare il candidato sulla head della PR #74 e aggiornare descrizione e
checkpoint. Leggere la CI una sola volta: se pendente, riportarla e fermarsi,
senza polling o dichiarazioni di verde. Il checkpoint operativo finale nella
PR deve indicare SHA preciso, risultato osservato CI, percorso manuale, limiti,
saldo, worktree e processi/porte.

Prima di fermare API/web controllare nel DB nessun PENDING/RUNNING e nessun
tentativo RUNNING. Identificare i PID dai comandi e dai log del worktree, non
dalla sola porta. Arresto con segnale console gestito da Uvicorn/Next; verificare
log di shutdown e porte libere. Non fermare PostgreSQL, non eliminare directory,
non alterare configurazione, ledger o catture. Se il test e ancora in attesa
dell'utente, dichiarare esplicitamente che i servizi restano disponibili e
la chiusura e differita al controllo successivo.
