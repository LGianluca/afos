# PR74: ripresa della prova manuale su fonti salvate

Stato autoritativo: [checkpoint di chiusura](../agent/checkpoint-pr74-session-close-20260908.md).
API/web arrestati; PostgreSQL e dati preservati. PR non conclusa.
Nessun nuovo grant o inferenza autorizzato alla chiusura.

## Percorso concreto da riprendere

1. Leggere AGENTS.md e checkpoint, verificare Git, CI e saldo corrente in sola
   lettura. Usare i comandi di avvio del checkpoint, senza inizializzare ledger,
   ripetere test o sovrascrivere log/catture.
2. Aprire la conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea` nel progetto
   `0f4adc34-d8c6-4c78-b8f4-8831d7a654e0` su localhost:3000.
3. Il quarto messaggio, sequenza 6, e gia salvato. Turno
   `c6e69a0c-94eb-4baa-82b0-af5c8500084b`, intent conversation,
   FAILED/budget_exhausted, zero tentativi. Non reinviarlo. Il terzo turno
   esaurito resta intatto; il report PARTIAL appartiene al secondo.
4. Saldo alla chiusura: 0 OR / 0 Exa / 0 ricerche. Solo dopo una nuova
   autorizzazione esplicita registrare una sola volta il necessario +1 OR,
   zero Exa/ricerche, con limite operativo concordato e zero retry automatici.
   Questa istruzione non e un'autorizzazione. Non usare il grant storico.
5. Aggiornare cronologia e stato senza inferenza; verificare che il quarto
   turno sia ancora l'ultimo e che Riprova risposta sia disponibile.
   Soltanto l'utente premera il pulsante una volta su quel turno.
6. Attendere l'esito senza nuovi invii o retry. Informazioni mancanti dichiarate
   sono accettabili; allegati mai acquisiti non possono essere presentati come letti.

## Verifica dopo il gesto utente

- Stesso messaggio/turno, primo tentativo effettivo conversation, risposta
  assistant salvata una volta e associata a turno/tentativo.
- Audit saved_research: turno del report, hash report/proiezione/sorgenti,
  anchor incluse e omissioni. Una chiamata conversation, zero Exa/ricerche.
- Riapertura GET: risposta e report persistiti senza nuova inferenza o duplicati.
  Preservare bozza, posizione di lettura e sessione browser dell'utente.
- Ledger: una nuova prenotazione OR e osservazione se disponibile; nessun reset,
  rimborso o tentativo aggiuntivo sui turni storici esauriti.
- In caso di blocco, conservarlo e diagnosticarlo senza retry autonomo.
  Non dichiarare conclusa la PR senza prova live e gate CI richiesti.

Le regressioni offline e scroll sono gia passate: non ripeterle senza nuovi
cambiamenti o difetti. Il checkpoint distingue cio che e gia verificato dalla
prova live ancora mancante. Nessun merge o deploy autorizzato.
