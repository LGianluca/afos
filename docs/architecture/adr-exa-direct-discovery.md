# ADR — Discovery indipendente dal modello via Exa

Stato: approvato per implementazione offline, 8 settembre 2026. Scope PR #74.

Il server tool OpenRouter ha restituito tool_calls e citazioni senza una
conclusione accettabile verificabile; corpo/call mancanti impediscono di
dimostrarne il completamento. edf77adc non corregge quel comportamento live.

Decisione: iniettare WebDiscovery nel provider di ricerca. ExaWebDiscovery
esegue un solo POST /search (auto, massimo tre risultati, text/highlights false,
nessun summary). La query deriva dal profilo già validato, senza LLM aggiuntivo.
SearchHit, reader isolato HTML/PDF, controllo SSRF, evidenze e persistenza restano
gli stessi. Profilo e confronto restano DeepSeek via OpenRouter/StreamLake;
il report viene assemblato dal runner. Nessun nuovo SDK, framework o agente.

AFOS_RESEARCH_DISCOVERY_PROVIDER=exa è opt-in e richiede EXA_API_KEY indipendente.
Default OpenRouter e adapter OpenAI preservati; configurazioni incompatibili
disabilitano la ricerca senza fallback. Nessun cambiamento chat.

Exa ritorna risultati, non fatti verificati. Lista vuota è un esito valido;
risultati mancanti/malformati sono errore. URL e titoli validati, niente snippet
promosso a evidenza. Autenticazione x-api-key confinata alla connessione Exa;
reader subprocess conserva l'allowlist dell'ambiente senza credenziali.

Timeout connettore massimo 100 s, incluso body, sotto la scadenza assoluta del
runner. Nessun retry, redirect provider, continuazione o I/O in transazione DB.
Errori/cancellazione conservano audit limitato; byte di risposta limitati.

Ledger: reservations/grants storici invariati. Nuova sezione services con grant
espliciti, prenotazioni per openrouter/exa e osservazioni correlate. Una chiamata
interrotta resta prenotata anche se il consumo remoto è ignoto; nessun rimborso.
Una risposta Search valida attesta una richiesta Exa completata, non il numero
di operazioni interne del motore. costDollars è solo estimated_cost_usd;
cost_usd resta null quando la spesa effettiva non è attestata. Nessun token Exa
inventato. Il quarto grant storico è riconosciuto senza aggiungerlo nuovamente.

Launcher con ledger esistente e lock di processo; nessun reset/grant all'avvio.
Il probe è preflight di default; l'esecuzione richiede flag esplicito, budget,
chiave, candidato pulito ed esclusività del file risultato. Non usa DB.

Conseguenze: nuova credenziale e fatturazione Exa. Il percorso completo richiede
2 POST OpenRouter +1 POST Exa (una ricerca), più letture delle fonti. Discovery
isolata richiede solo un POST Exa. Il budget monetario USD 0,10 è operativo,
non un tetto garantito dall'applicazione. Nessuna prova live autorizzata ora.

Contratto verificato: [Exa Search](https://exa.ai/docs/reference/search),
[prezzi](https://exa.ai/pricing). Dettagli e comandi: [runbook](../agent/exa-direct-runbook.md).
