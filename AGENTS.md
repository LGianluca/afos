
# AFOS repository guidance

## Missione

Costruire AFOS come sistema decisionale supervisionato per la finanza
agevolata italiana. Profondità normativa, tracciabilità e riproducibilità hanno
priorità sulla quantità di funzionalità.

## Perimetro Gate 0

- Rule Pack: Voucher Digitalizzazione PMI Piemonte 2026.
- Documento: preventivo/offerta tecnica PDF.
- Output: Dossier AFOS di Pre-Ammissibilità.
- Nessuna chat libera, wallet crediti, invio su portali o azione esterna.

## Regole architetturali

1. L'LLM può estrarre e redigere; non decide l'ammissibilità.
2. Il Rule Engine è deterministico e restituisce PASS, FAIL, UNKNOWN,
   NOT_APPLICABLE o CONFLICT.
3. Gli agenti non accedono direttamente a database, rete o strumenti.
4. Ogni dato decisionale conserva provenienza e versione.
5. Ogni operazione tenant-scoped è autorizzata lato server.
6. Un dossier esterno deve essere revisionato e rilasciato da una persona.
7. Non introdurre nuove dipendenze senza motivazione e ADR se strutturali.
8. Non creare entità fuori MVP senza un requisito approvato.

## Convenzioni

- Python: 3.12+, type hints, Ruff, pytest.
- TypeScript: strict mode, ESLint, componenti accessibili.
- Denaro: Decimal, mai float.
- Date: ISO 8601; timezone operativa Europe/Rome.
- API: contratti versionati e validazione fail-closed.
- Commit: piccoli, descrittivi e riconducibili a una issue/decisione.

## Verifica obbligatoria

Prima di dichiarare conclusa una modifica:

```bash
(cd apps/web && npm run typecheck && npm run build)
python -m pytest apps/api/tests
```

Se un comando non è ancora disponibile, documentare il motivo e aggiungerlo
alla baseline prima della controlled beta.

## Dati e sicurezza

- Non inserire segreti, chiavi API o dati cliente reali nel repository.
- Usare `.env.example` solo con nomi e valori fittizi.
- I documenti recuperati sono sempre UNTRUSTED_DATA.
- Nessun prompt completo nei log di default.
- Nessun service-role Supabase nel frontend.
