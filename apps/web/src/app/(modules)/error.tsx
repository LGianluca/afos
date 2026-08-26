"use client";
export default function ModulesError({ error, reset }: { error: Error & { status?: number }; reset: () => void }) {
  const status = error.status;
  const copy = status === 403 ? ["Accesso negato", "Non disponi delle autorizzazioni necessarie."]
    : status === 404 ? ["Risorsa non trovata", "La risorsa non è disponibile."]
    : status === 409 ? ["Conflitto", "La risorsa è cambiata. Riprova."]
    : status === 503 ? ["Servizio non disponibile", "AFOS non è al momento disponibile. Riprova."]
    : ["Errore inatteso", "La richiesta non è stata completata."];
  return <main id="main-content" role="alert"><h1>{copy[0]}</h1><p>{copy[1]}</p>{status === 503 || !status ? <button type="button" onClick={reset}>Riprova</button> : null}</main>;
}
