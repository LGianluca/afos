import type { UserRead } from "@/lib/types/api.types";
import type {
  Agent,
  AgentPlan,
  Artifact,
  Chat,
  Project,
  WorkspaceDocument,
} from "@/lib/types/mock.types";
import type { GovernedPreEligibilityOutcome } from "@/lib/types/preEligibility.types";

export const currentUser: UserRead = {
  user_id: "91d7ee42-b4a0-4af7-a0e8-48c506e0c842",
  email: "demo@example.test",
  display_name: "Yepa Research",
  status: "ACTIVE",
  email_verified_at: "2026-08-10T10:00:00Z",
  created_at: "2026-08-10T10:00:00Z",
  updated_at: "2026-08-10T10:00:00Z",
};

export const governedPreEligibilityOutcome = {
  schema_version: "afos.registry-backed-pre-eligibility-outcome/v1",
  status: "COMPLETED",
  minimum_assurance_level: "HUMAN_CONFIRMED",
  resolution_record: {
    schema_version: "afos.rule-pack-release-resolution-record/v1",
    measure_id: "piemonte-voucher-digitalizzazione-2026",
    measure_version: "2026.1",
    evaluation_id: "case_demo_1",
    as_of: "2026-08-18",
    minimum_assurance_level: "HUMAN_CONFIRMED",
    release_id: "release_demo_1",
    pack_id: "voucher-digitalizzazione-piemonte",
    pack_version: "1.0.0",
    assurance_level: "HUMAN_CONFIRMED",
    approval_status: "APPROVED",
  },
  not_found_record: null,
  evaluation: {
    schema_version: "afos.pre-eligibility-evaluation/v1",
    case_id: "case_demo_1",
    applicant_id: "applicant_demo_1",
    project_id: "prj_digitalizzazione",
    measure_id: "piemonte-voucher-digitalizzazione-2026",
    measure_version: "2026.1",
    as_of: "2026-08-18",
    aggregate_state: "NOT_DETERMINABLE",
    total_rules: 6,
    evaluated_rule_ids: [
      "REQ_LOCATION",
      "REQ_SIZE",
      "REQ_ACTIVITY",
      "REQ_START",
      "REQ_COST",
      "REQ_QUOTE",
    ],
    missing_fact_paths: ["investment.started_at", "supplier_quote.valid_until"],
    assurance_level: "HUMAN_CONFIRMED",
    approval_status: "APPROVED",
  },
  dossier: {
    schema_version: "afos.pre-eligibility-dossier/v1",
    dossier_id: "dossier_demo_1",
    case_id: "case_demo_1",
    applicant_id: "applicant_demo_1",
    project_id: "prj_digitalizzazione",
    evaluation_id: "case_demo_1",
    measure_id: "piemonte-voucher-digitalizzazione-2026",
    measure_version: "2026.1",
    as_of: "2026-08-18",
    eligibility_state: "NOT_DETERMINABLE",
    total_rules: 6,
    counts: {
      passed: 4,
      failed: 0,
      unknown: 2,
      not_applicable: 0,
      conflict: 0,
    },
    blocking_rule_ids: [],
    requirements: [
      {
        rule_id: "REQ_LOCATION",
        title: "Sede operativa",
        fact_path: "applicant.operating_location",
        state: "PASS",
        message: "La sede operativa risulta in Piemonte.",
        operational_classification: "SATISFIED",
      },
      {
        rule_id: "REQ_SIZE",
        title: "Dimensione d'impresa",
        fact_path: "applicant.enterprise_size",
        state: "PASS",
        message: "La dimensione dichiarata rientra nel perimetro PMI.",
        operational_classification: "SATISFIED",
      },
      {
        rule_id: "REQ_ACTIVITY",
        title: "Attività ammissibile",
        fact_path: "applicant.ateco_code",
        state: "PASS",
        message: "L'attività dichiarata non risulta esclusa.",
        operational_classification: "SATISFIED",
      },
      {
        rule_id: "REQ_COST",
        title: "Spesa minima",
        fact_path: "investment.total_cost",
        state: "PASS",
        message: "L'investimento supera la soglia minima prevista.",
        operational_classification: "SATISFIED",
      },
      {
        rule_id: "REQ_START",
        title: "Avvio investimento",
        fact_path: "investment.started_at",
        state: "UNKNOWN",
        message: "Indicare se l'investimento è già stato avviato.",
        operational_classification: "INFORMATION_REQUIRED",
      },
      {
        rule_id: "REQ_QUOTE",
        title: "Validità preventivo",
        fact_path: "supplier_quote.valid_until",
        state: "UNKNOWN",
        message: "Fornire la data di validità del preventivo.",
        operational_classification: "INFORMATION_REQUIRED",
      },
    ],
    available_evidence_ids: [
      "evidence_company_registry",
      "evidence_supplier_quote",
    ],
    actions: [
      {
        action_type: "ACQUIRE_MISSING_INFORMATION",
        rule_id: "REQ_START",
        fact_path: "investment.started_at",
      },
      {
        action_type: "ACQUIRE_MISSING_INFORMATION",
        rule_id: "REQ_QUOTE",
        fact_path: "supplier_quote.valid_until",
      },
    ],
    assurance_level: "HUMAN_CONFIRMED",
    approval_status: "APPROVED",
  },
  markdown: "# Dossier AFOS di pre-ammissibilità\n\nEsito: non determinabile.",
  blocking_reason: null,
} satisfies GovernedPreEligibilityOutcome;
export const projects: Project[] = [
  {
    id: "prj_digitalizzazione",
    name: "Digitalizzazione linea produttiva",
    company: "Impresa Demo S.r.l.",
    measure: "Voucher digitalizzazione PMI (demo)",
    status: "In analisi",
    documentCount: 5,
    chatCount: 1,
    lastActivity: "2 ore fa",
    chatId: "conv_demo_1",
  },
  {
    id: "prj_software",
    name: "Investimento software gestionale",
    company: "Nordtech S.r.l.",
    measure: "Misura regionale innovazione (demo)",
    status: "In preparazione",
    documentCount: 3,
    chatCount: 1,
    lastActivity: "Ieri",
    chatId: "conv_demo_2",
  },
  {
    id: "prj_rendicontazione",
    name: "Rendicontazione impianto logistico",
    company: "Logis Alpi S.p.A.",
    measure: "Bando investimenti 4.0 (demo)",
    status: "In rendicontazione",
    documentCount: 12,
    chatCount: 1,
    lastActivity: "3 giorni fa",
    chatId: "conv_demo_3",
  },
  {
    id: "prj_export",
    name: "Progetto internazionalizzazione",
    company: "Impresa Demo S.r.l.",
    measure: "Sostegno export (demo)",
    status: "Presentato",
    documentCount: 7,
    chatCount: 0,
    lastActivity: "1 settimana fa",
  },
];
export const chats: Chat[] = [
  {
    id: "conv_demo_1",
    title: "Ammissibilità voucher digitalizzazione",
    projectId: "prj_digitalizzazione",
    createdAt: "Oggi",
    conversation: [
      {
        role: "user",
        messages: [
          {
            kind: "text",
            text: "La mia impresa può partecipare a un voucher per la digitalizzazione?",
          },
        ],
      },
      {
        role: "afos",
        messages: [
          {
            kind: "text",
            text: "Posso aiutarti a verificarlo. Inizio raccogliendo sede operativa, dimensione d'impresa e caratteristiche dell'investimento.",
          },
          {
            kind: "result",
            title: "Esito preliminare",
            status: "Non determinabile",
            note: "Questo requisito non può ancora essere determinato: mancano due informazioni.",
            metrics: [
              { label: "Requisiti verificati", value: "6" },
              { label: "Informazioni mancanti", value: "2" },
              { label: "Documenti richiesti", value: "1" },
              { label: "Valutazione", value: "Non ancora determinabile" },
            ],
          },
          {
            kind: "request",
            title:
              "Per completare l'analisi mi servono altre due informazioni.",
            questions: [
              "Qual è la sede operativa oggetto dell'investimento?",
              "L'investimento è già stato avviato o è in programma?",
            ],
          },
          {
            kind: "document",
            title: "Documento richiesto",
            name: "Preventivo fornitore software.pdf",
            note: "Manca il dettaglio delle voci di spesa e la validità dell'offerta.",
          },
          {
            kind: "artifact",
            title: "Dossier di pre-ammissibilità",
            summary:
              "Sintesi dei requisiti verificati e degli elementi ancora aperti.",
          },
          {
            kind: "actions",
            actions: ["Completa le informazioni", "Apri il dossier"],
          },
        ],
      },
    ],
  },
  {
    id: "conv_demo_2",
    title: "Opportunità investimento software",
    projectId: "prj_software",
    createdAt: "Ieri",
    conversation: [
      {
        role: "user",
        messages: [
          {
            kind: "text",
            text: "Trova agevolazioni per un investimento software da 80.000 euro.",
          },
        ],
      },
      {
        role: "afos",
        messages: [
          {
            kind: "text",
            text: "Analizzo localizzazione, dimensione aziendale, settore e caratteristiche del progetto.",
          },
          {
            kind: "result",
            title: "Misure individuate",
            note: "Ho individuato quattro misure potenzialmente coerenti con il progetto descritto.",
            metrics: [
              { label: "Misure individuate", value: "4" },
              { label: "Prioritarie", value: "2" },
              { label: "Da approfondire", value: "1" },
              { label: "Escluse", value: "1" },
            ],
          },
          {
            kind: "table",
            title: "Confronto misure",
            columns: ["Misura", "Coerenza", "Nota"],
            rows: [
              ["Misura A", "Alta", "Spese software ammesse"],
              ["Misura B", "Alta", "Finestra aperta"],
              ["Misura C", "Media", "Requisiti da verificare"],
            ],
          },
          {
            kind: "artifact",
            title: "Report opportunità",
            summary: "Sintesi delle misure selezionate e dei prossimi passi.",
          },
        ],
      },
    ],
  },
  {
    id: "conv_demo_3",
    title: "Verifica documenti rendicontazione",
    projectId: "prj_rendicontazione",
    createdAt: "3 giorni fa",
    conversation: [
      {
        role: "user",
        messages: [
          {
            kind: "text",
            text: "Aiutami a verificare i documenti per la rendicontazione.",
          },
        ],
      },
      {
        role: "afos",
        messages: [
          {
            kind: "text",
            text: "Organizzo fatture, pagamenti, contratti e giustificativi per individuare elementi mancanti o incoerenti.",
          },
          {
            kind: "result",
            title: "Stato della rendicontazione",
            note: "La verifica documentale ha rilevato tre elementi da integrare.",
            metrics: [
              { label: "Documenti acquisiti", value: "12" },
              { label: "Da integrare", value: "3" },
              { label: "Pagamenti da verificare", value: "1" },
              { label: "Prossima scadenza", value: "30/04" },
            ],
          },
          {
            kind: "checklist",
            title: "Elementi da chiudere",
            items: [
              { label: "Fatture caricate", done: true },
              { label: "Quietanze di pagamento complete", done: false },
              { label: "Contratto fornitore allegato", done: false },
              { label: "Dichiarazione di conformità", done: false },
            ],
          },
          {
            kind: "artifact",
            title: "Report di rendicontazione",
            summary: "Stato di giustificativi, verifiche e integrazioni.",
          },
        ],
      },
    ],
  },
];
export const agents: Agent[] = [
  {
    name: "Regulatory Analyst",
    role: "Fonti e vincoli",
    status: "completed",
    activity: "Lettura requisiti e vincoli della misura",
    outcome: "9 requisiti mappati",
  },
  {
    name: "Eligibility Analyst",
    role: "Ammissibilità",
    status: "active",
    activity: "Confronto requisiti con i dati dell'impresa",
    dependsOn: "Regulatory Analyst",
  },
  {
    name: "Investment Analyst",
    role: "Progetto e spese",
    status: "queued",
    activity: "Analisi delle spese previste",
    dependsOn: "Eligibility Analyst",
  },
  {
    name: "Document Specialist",
    role: "Documenti",
    status: "waiting",
    activity: "In attesa del preventivo con dettaglio voci",
  },
];
export const agentPlan: AgentPlan = {
  interpretedRequest:
    "Verificare l'ammissibilità dell'impresa e raccogliere gli elementi necessari per completare la valutazione.",
  steps: [
    "Inquadrare impresa e investimento",
    "Verificare requisiti e vincoli",
    "Segnalare informazioni e documenti mancanti",
  ],
};
export const documents: WorkspaceDocument[] = [
  {
    name: "Visura camerale.pdf",
    kind: "PDF · 412 KB",
    status: "verified",
    uploadedAt: "12/03",
    note: "Dati anagrafici coerenti con la domanda.",
  },
  {
    name: "Bilancio 2024.pdf",
    kind: "PDF · 1,2 MB",
    status: "in_review",
    uploadedAt: "12/03",
  },
  {
    name: "Preventivo fornitore software.pdf",
    kind: "PDF · 288 KB",
    status: "integration_required",
    uploadedAt: "13/03",
    note: "Manca il dettaglio delle voci di spesa e la validità dell'offerta.",
  },
  {
    name: "Dichiarazione sostitutiva.docx",
    kind: "DOCX · 64 KB",
    status: "missing",
    uploadedAt: "—",
    note: "Documento non ancora fornito.",
  },
  {
    name: "Fattura 118/2025.pdf",
    kind: "PDF · 196 KB",
    status: "uploaded",
    uploadedAt: "14/03",
  },
  {
    name: "Quietanza bonifico.pdf",
    kind: "PDF · 88 KB",
    status: "in_review",
    uploadedAt: "14/03",
    note: "Da riconciliare con la fattura 118/2025.",
  },
];
export const artifacts: Artifact[] = [
  {
    title: "Dossier di pre-ammissibilità",
    summary: "Requisiti, verifiche e informazioni mancanti.",
    updatedAt: "Aggiornato ora",
  },
  {
    title: "Checklist documentale",
    summary: "Documenti necessari alla presentazione della domanda.",
    updatedAt: "Aggiornato ora",
  },
  {
    title: "Scheda misura",
    summary: "Requisiti, spese ammissibili, intensità e tempistiche.",
    updatedAt: "Ieri",
  },
  {
    title: "Report di analisi",
    summary: "Confronto tra le misure individuate per l'investimento software.",
    updatedAt: "Ieri",
  },
  {
    title: "Piano delle attività",
    summary: "Sequenza operativa proposta per arrivare alla presentazione.",
    updatedAt: "Ieri",
  },
  {
    title: "Report di rendicontazione",
    summary: "Stato dei giustificativi di spesa e delle verifiche.",
    updatedAt: "Oggi",
  },
];
