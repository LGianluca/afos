export const it = {
  navigation: {
    ariaLabel: "Navigazione principale",
    newConversation: "Nuova conversazione",
    operationalFolders: "Cartelle operative",
    projects: "I miei progetti",
    recentProjects: "Progetti recenti",
    conversations: "Conversazioni",
    settings: "Impostazioni",
    theme: "Tema",
    open: "Apri navigazione",
    close: "Chiudi navigazione",
    skipToContent: "Vai al contenuto",
  },
  operationalFolders: [
    {
      id: "trova-opportunita",
      name: "Trova opportunità",
      intro:
        "Descrivi l'impresa e l'investimento. AFOS organizzerà la ricerca delle misure potenzialmente coerenti.",
      prompts: [
        "Trova agevolazioni per un investimento software da 80.000 euro.",
        "Quali misure sono disponibili per una PMI piemontese?",
        "Cerca opportunità per internazionalizzazione e digitalizzazione.",
      ],
    },
    {
      id: "verifica-ammissibilita",
      name: "Verifica ammissibilità",
      intro:
        "Analizza requisiti, condizioni, dati aziendali e informazioni mancanti.",
      prompts: [
        "La mia impresa può partecipare a questa misura?",
        "Verifica i requisiti del bando che ho allegato.",
        "Quali informazioni mancano per completare l'analisi?",
      ],
    },
    {
      id: "analizza-una-misura",
      name: "Analizza una misura",
      intro:
        "Esamina fonti, requisiti, spese, intensità, tempistiche e vincoli.",
      prompts: [
        "Riassumi questa misura.",
        "Quali investimenti sono ammissibili?",
        "Analizza esclusioni, requisiti e massimali.",
      ],
    },
    {
      id: "prepara-la-domanda",
      name: "Prepara la domanda",
      intro: "Organizza informazioni e documenti necessari alla presentazione.",
      prompts: [
        "Crea la checklist documentale.",
        "Aiutami a strutturare il progetto.",
        "Prepara una bozza dei dati richiesti.",
      ],
    },
    {
      id: "documenti",
      name: "Documenti",
      intro: "Organizza e collega documenti, dichiarazioni ed evidenze.",
      prompts: [
        "Quali documenti devo ancora fornire?",
        "Analizza questo preventivo.",
        "Verifica se il documento è coerente con la misura.",
      ],
    },
    {
      id: "rendicontazione",
      name: "Rendicontazione",
      intro: "Controlla spese, documenti, pagamenti, scadenze ed evidenze.",
      prompts: [
        "Avvia la verifica della rendicontazione.",
        "Controlla questa fattura.",
        "Quali documenti mancano per chiudere la pratica?",
      ],
    },
  ],
  agents: [
    {
      name: "Opportunity Scout",
      short: "Ricerca e seleziona le misure.",
      description:
        "Ricerca misure e opportunità coerenti con impresa, territorio e investimento.",
    },
    {
      name: "Eligibility Analyst",
      short: "Verifica i requisiti di ammissibilità.",
      description:
        "Verifica requisiti soggettivi, dimensionali e finanziari prima di procedere.",
    },
    {
      name: "Regulatory Analyst",
      short: "Interpreta fonti, norme e vincoli.",
      description:
        "Legge bandi, allegati, esclusioni e vincoli normativi senza perdere i dettagli.",
    },
    {
      name: "Investment Analyst",
      short: "Analizza progetto, investimenti e spese.",
      description:
        "Struttura investimenti, costi e scenari di agevolazione in modo verificabile.",
    },
    {
      name: "Document Specialist",
      short: "Organizza e verifica i documenti.",
      description:
        "Classifica documenti, estrae dati e segnala incongruenze o informazioni mancanti.",
    },
    {
      name: "Application Specialist",
      short: "Supporta la preparazione della domanda.",
      description:
        "Organizza la pratica e prepara contenuti, checklist e passaggi di presentazione.",
    },
    {
      name: "Reporting Specialist",
      short: "Gestisce rendicontazione e giustificativi.",
      description:
        "Controlla spese, pagamenti, evidenze e documenti per la rendicontazione.",
    },
    {
      name: "Deadline Monitor",
      short: "Controlla scadenze e finestre operative.",
      description:
        "Tiene sotto controllo finestre, scadenze e dipendenze operative della pratica.",
    },
    {
      name: "Quality Reviewer",
      short: "Verifica coerenza e qualità finale.",
      description:
        "Esegue il controllo finale di coerenza, completezza e qualità dell'output.",
    },
  ],
  settings: {
    eyebrow: "Workspace dimostrativo",
    title: "Impostazioni",
    lede: "Configurazione dimostrativa. Nessun account reale collegato.",
    account: "Account",
    name: "Nome",
    email: "Email",
    status: "Stato",
    activeSkills: "Competenze attive",
  },
  home: {
    teamTitle: "Tu parli con AFOS. Il team giusto si mette al lavoro.",
    teamDescription:
      "Nove competenze specializzate, coordinate da un unico orchestratore.",
    openDetail: "Apri dettaglio",
    closeDetail: "Chiudi dettaglio",
    skillEyebrow: "Competenza AFOS",
    coordinatedBy:
      "Coordinata dall'orchestratore AFOS nel contesto della pratica.",
    prompts: [
      "Verifica l'ammissibilità della mia impresa",
      "Trova agevolazioni per questo investimento",
      "Analizza un bando",
      "Prepara la documentazione necessaria",
      "Controlla le spese ammissibili",
      "Avvia una rendicontazione",
    ],
  },
  orgChart: {
    eyebrow: "Come lavora AFOS",
    title: "Tu parli con AFOS. Il team giusto si mette al lavoro.",
    flow: "Input → elaborazione → output",
    userRequest: "Richiesta dell'utente",
    layer: "Orchestration layer",
    orchestrator: "AFOS Orchestrator",
    orchestratorDescription:
      "Interpreta la richiesta, definisce il piano e coordina le competenze necessarie.",
    processingStage: "01 · Elaborazione coordinata",
    outputStage: "02 · Output per l'utente",
    outputLabel: "Output",
    outputs: [
      {
        name: "Trova opportunità",
        description: "Individua le misure potenzialmente coerenti.",
      },
      {
        name: "Verifica l'ammissibilità",
        description: "Confronta requisiti, dati e documenti.",
      },
      {
        name: "Gestisci il progetto",
        description: "Mantiene ordinati attività, risultati e scadenze.",
      },
    ],
    demoNote:
      "Struttura dimostrativa: nessuna attività viene avviata o salvata in questa versione.",
  },
  folders: {
    fallbackTitle: "Cartella operativa",
    subtitle: "Cartella operativa",
    fallbackIntro: "Descrivi la tua richiesta ad AFOS.",
  },
  foldersPage: {
    title: "Cartelle operative",
    lede:
      "Scegli un flusso operativo per ricercare opportunità, verificare requisiti, preparare domande e gestire documenti.",
    cardLabel: "Flusso operativo",
    metadata: (prompts: number) => `${prompts} richieste suggerite`,
  },
  preEligibility: {
    received:
      "Richiesta ricevuta. Ecco l'esito dimostrativo del workflow governato.",
    completedTitle: "Valutazione di pre-ammissibilità",
    blockedTitle: "Valutazione non completata",
    notFoundTitle: "Misura non disponibile",
    requirementsChecked: "Requisiti verificati",
    requirementsSatisfied: "Soddisfatti",
    informationRequired: "Informazioni mancanti",
    conflicts: "Conflitti da revisionare",
    nextActions: "Informazioni e verifiche necessarie",
    dossierTitle: "Dossier di pre-ammissibilità",
    dossierSummary: "Valutazione, requisiti, evidenze e azioni successive.",
    completedNote:
      "Esito deterministico prodotto dal Rule Engine sulla base delle informazioni disponibili.",
    blockedNote:
      "Il workflow governato non ha prodotto risultati parziali utilizzabili.",
    notFoundNote:
      "Non è disponibile un Rule Pack approvato compatibile con misura, versione e data di valutazione.",
  },
  chat: {
    projectPath: "Percorso progetto",
    projects: "I miei progetti",
    openPanel: "Apri pannello",
    closePanel: "Chiudi pannello",
    openContextPanel: "Apri pannello contestuale",
    closeContextPanel: "Chiudi pannello contestuale",
    conversation: "Conversazione dimostrativa",
    user: "Tu",
    flow: "input → elaborazione → output",
    suggestedRequests: "Richieste suggerite",
    send: "Invia",
    message: "Messaggio",
  },
  contextPanel: {
    ariaLabel: "Contesto della conversazione",
    title: "Contesto",
    demoData: "Dati demo",
    tabsLabel: "Contesto",
    tabs: { agents: "Agenti", documents: "Documenti", results: "Risultati" },
    interpretedRequest: "Richiesta interpretata",
    activatedAgents: "Agenti attivati",
    agentStatuses: {
      active: "in corso",
      completed: "completato",
      waiting: "in attesa di informazioni",
      queued: "in coda",
    },
    dependsOn: "dipende da",
    documentStatuses: {
      uploaded: "caricato",
      verified: "verificato",
      in_review: "in verifica",
      integration_required: "da integrare",
      missing: "mancante",
    },
    resultsIntro: "Output dimostrativi prodotti da AFOS.",
  },
  messages: {
    inProgress: "in corso",
    comparison: "Confronto",
    resultAvailable: "Risultato disponibile",
    open: "Apri",
  },
  composer: {
    emptyRequest: "Scrivi una richiesta prima di avviare la demo.",
    localDemoNotice:
      "Demo locale: invio e generazione saranno collegati alle API in una fase successiva.",
    demoAttachmentName: "documento-demo.pdf",
    attachmentSize: "1,2 MB",
    attachedDocuments: "Documenti demo allegati",
    removeAttachment: (name: string) => `Rimuovi ${name}`,
    homePlaceholder:
      "Chiedi ad AFOS di analizzare un'opportunità, verificare un requisito o organizzare una pratica…",
    placeholder: "Scrivi una richiesta…",
    suggestions: "Richieste suggerite",
    attachDocument: "Allega documento",
    newAnalysis: "Nuova analisi",
    collapse: "Riduci campo",
    expand: "Espandi campo",
    fileLimits: "PDF, DOCX, XLSX, JPG · max 20 MB (simulato)",
  },
  artifactDialog: {
    eyebrow: "Risultato dimostrativo",
    close: "Chiudi",
    closePreview: "Chiudi anteprima",
    messagePreview: "Anteprima del risultato",
    contents: "Cosa contiene",
    items: [
      "Sintesi dell'analisi e delle verifiche svolte.",
      "Elementi da approfondire e informazioni da integrare.",
      "Contesto, prossimi passi e attività collegate.",
    ],
    localPreview: "Anteprima locale: nessun file è stato generato o salvato.",
  },
  themeSwitcher: {
    ariaLabel: "Tema dell'interfaccia",
    light: "Tema chiaro",
    dark: "Tema scuro",
    system: "Tema di sistema",
  },
  homePage: {
    eyebrow: "AI workspace per la finanza agevolata",
    title: "Cosa vuoi fare oggi?",
    lede: "Descrivi la tua impresa, il tuo investimento o la misura che vuoi analizzare.",
    ledeDetail:
      "AFOS attiverà e coordinerà le competenze necessarie per svolgere il compito.",
    simulations: "Simulazioni disponibili",
    demoLabel: "demo",
    startAnalysis: "Inizia analisi",
    newRequest: "Nuova richiesta",
  },
  landing: {
    eyebrow: "AI workspace per la finanza agevolata",
    titlePrefix: "Un team di",
    titleEmphasis: "Agenti AI",
    titleSuffix: "per la Finanza Agevolata.",
    titleSuffixFirst: "per la Finanza",
    titleSuffixLast: "Agevolata.",
    signIn: "Accedi",
    accessDemo: "Accedi alla demo",
    discover: "Scopri AFOS",
    pillars: ["Opportunità", "Ammissibilità", "Gestione del progetto"],
    workspaceAccess: "Accesso al workspace",
    welcome: "Bentornato in AFOS.",
    loginLede:
      "Accedi al tuo workspace per continuare a lavorare su opportunità, verifiche e progetti.",
    accountMode: "Modalità account",
    createAccount: "Crea account",
    email: "Email",
    emailPlaceholder: "nome@azienda.it",
    password: "Password",
    passwordPlaceholder: "••••••••",
    rememberMe: "Ricordami",
    forgotPassword: "Password dimenticata?",
    or: "Oppure",
    google: "Continua con Google",
    googleNotice: "Accesso Google disponibile con il backend auth.",
  },
  projectsPage: {
    eyebrow: "Cartella operativa",
    title: "I miei progetti",
    lede: "Progetti attivi, misure collegate, documenti e conversazioni. Dati dimostrativi.",
    metadata: (documents: number, conversations: number, activity: string) =>
      `${documents} documenti · ${conversations} conversazioni · ${activity}`,
  },
  chatRoute: {
    now: "Ora",
    newConversation: "Nuova conversazione",
    orchestrator: "AFOS orchestratore",
    intro:
      "Descrivi la tua richiesta: AFOS interpreta l'obiettivo e attiva le competenze necessarie.",
    prompts: [
      "Verifica i requisiti della misura",
      "Quali documenti mancano?",
      "Riassumi lo stato del progetto",
    ],
  },
  projectRoute: {
    fallbackTitle: "Progetto",
    fallbackSubtitle: "Progetto dimostrativo",
    intro:
      "Contesto di progetto: documenti e risultati restano collegati a questa conversazione.",
    prompts: [
      "Riepiloga lo stato del progetto",
      "Quali documenti mancano?",
      "Quali scadenze sono imminenti?",
    ],
  },
} as const;
