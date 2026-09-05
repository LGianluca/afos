export const it = {
  conversation: {
    title: "Conversazione AFOS",
    create: "Nuova conversazione",
    creating: "Creazione in corso…",
    retryCreate: "Riprova creazione",
    send: "Invia messaggio",
    retrySend: "Riprova invio",
    retryResponse: "Riprova risposta",
    startResponse: "Avvia risposta",
    refresh: "Aggiorna cronologia e stato",
    notice: "Assistenza generale. Le risposte non sono valutazioni di ammissibilità: il Rule Engine non è ancora collegato al dialogo.",
  },
  navigation: {
    ariaLabel: "Navigazione principale",
    projects: "I miei progetti",
    recentProjects: "Progetti recenti",
    conversations: "Conversazioni",
    conversationsUnavailable:
      "Conversazioni non disponibili: il backend non espone ancora questa funzionalità.",
    settings: "Impostazioni",
    theme: "Tema",
    open: "Apri navigazione",
    close: "Chiudi navigazione",
    skipToContent: "Vai al contenuto",
  },
  agents: [
    {
      name: "Opportunity Scout",
      short: "Ricerca e selezione delle misure.",
      description:
        "Competenza prevista per ricercare misure coerenti con impresa, territorio e investimento.",
    },
    {
      name: "Eligibility Analyst",
      short: "Analisi dei requisiti di ammissibilità.",
      description:
        "Competenza prevista per analizzare requisiti soggettivi, dimensionali e finanziari.",
    },
    {
      name: "Regulatory Analyst",
      short: "Analisi di fonti, norme e vincoli.",
      description:
        "Competenza prevista per leggere bandi, allegati, esclusioni e vincoli normativi.",
    },
    {
      name: "Investment Analyst",
      short: "Analisi di progetto, investimenti e spese.",
      description:
        "Competenza prevista per strutturare investimenti, costi e scenari di agevolazione.",
    },
    {
      name: "Document Specialist",
      short: "Classificazione e verifica documentale.",
      description:
        "Competenza prevista per classificare documenti ed estrarre dati verificabili.",
    },
    {
      name: "Application Specialist",
      short: "Organizzazione della pratica.",
      description:
        "Competenza prevista per organizzare contenuti e checklist della pratica.",
    },
    {
      name: "Reporting Specialist",
      short: "Rendicontazione e giustificativi.",
      description:
        "Competenza prevista per controllare spese, pagamenti ed evidenze.",
    },
    {
      name: "Deadline Monitor",
      short: "Scadenze e finestre operative.",
      description:
        "Competenza prevista per rilevare scadenze e dipendenze temporali.",
    },
    {
      name: "Quality Reviewer",
      short: "Controllo di coerenza e qualità.",
      description:
        "Competenza prevista per la revisione umana assistita degli output.",
    },
  ],
  settings: {
    eyebrow: "Workspace autenticato",
    title: "Impostazioni",
    lede: "Dati dell’account restituiti dal servizio AFOS.",
    account: "Account",
    name: "Nome",
    email: "Email",
    status: "Stato",
    activeSkills: "Catalogo editoriale delle competenze previste",
  },
  home: {
    teamTitle: "Competenze previste per AFOS",
    teamDescription:
      "Tassonomia editoriale delle competenze; non rappresenta agenti attivi o risultati persistiti.",
    openDetail: "Apri descrizione",
    closeDetail: "Chiudi descrizione",
    skillEyebrow: "Competenza prevista",
    coordinatedBy:
      "Descrizione editoriale. L’orchestrazione operativa non è disponibile in questa versione.",
  },
  orgChart: {
    eyebrow: "Architettura funzionale prevista",
    title: "Tassonomia editoriale delle competenze AFOS",
    flow: "Input → elaborazione → output",
    userRequest: "Richiesta dell’utente",
    layer: "Livello di orchestrazione previsto",
    orchestrator: "AFOS Orchestrator",
    orchestratorDescription:
      "Componente previsto per interpretare la richiesta e coordinare le competenze.",
    processingStage: "01 · Competenze previste",
    outputStage: "02 · Categorie di output previste",
    outputLabel: "Categoria",
    outputs: [
      {
        name: "Trova opportunità",
        description: "Individuazione delle misure potenzialmente coerenti.",
      },
      {
        name: "Verifica l’ammissibilità",
        description: "Confronto tra requisiti, dati e documenti.",
      },
      {
        name: "Gestisci il progetto",
        description: "Organizzazione di attività, risultati e scadenze.",
      },
    ],
    scopeNote:
      "Schema puramente editoriale: non indica attività avviate, dati persistiti o capability operative.",
  },
  themeSwitcher: {
    ariaLabel: "Tema dell’interfaccia",
    light: "Tema chiaro",
    dark: "Tema scuro",
    system: "Tema di sistema",
  },
  homePage: {
    eyebrow: "Sistema supervisionato per la finanza agevolata",
    title: "Workspace AFOS",
    lede: "Gestisci progetti, dossier e metadati documentali tramite le API AFOS.",
    ledeDetail:
      "Conversazioni e valutazione governed restano indisponibili fino ai rispettivi contratti backend.",
  },
  landing: {
    eyebrow: "Sistema supervisionato per la finanza agevolata",
    titlePrefix: "Un sistema di",
    titleEmphasis: "analisi governata",
    titleSuffix: "per la Finanza Agevolata.",
    titleSuffixFirst: "per la Finanza",
    titleSuffixLast: "Agevolata.",
    signIn: "Accedi",
    accessWorkspace: "Accedi al workspace",
    discover: "Scopri AFOS",
    pillars: ["Tracciabilità", "Ammissibilità", "Revisione umana"],
    workspaceAccess: "Accesso al workspace",
    welcome: "Bentornato in AFOS.",
    loginLede:
      "Accedi con un account reale per lavorare su organizzazioni, workspace e progetti.",
    accountMode: "Modalità account",
    createAccount: "Crea account",
    email: "Email",
    emailPlaceholder: "nome@azienda.it",
    password: "Password",
    passwordPlaceholder: "••••••••",
  },
  projectsPage: {
    eyebrow: "Workspace operativo",
    title: "I miei progetti",
    lede: "Progetti restituiti dalle API AFOS per il tenant corrente.",
    empty: "Non sono presenti progetti nel workspace corrente.",
  },
} as const;
