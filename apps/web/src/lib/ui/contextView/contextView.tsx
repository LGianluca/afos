import { FileBox, FileText } from "lucide-react";
import { copy } from "@/lib/i18n";
import styles from "./contextView.module.scss";
import { ContextViewProps } from "@/lib/types/ui.types";

const panelClass = `${styles.panel} p-4`;
const planClass = `${styles.plan} p-4`;
const planTitleClass = `${styles.planTitle} m-0 uppercase`;
const planRequestClass = `${styles.planRequest} d-block mt-2`;
const planStepsClass = `${styles.planSteps} grid g-3 m-0 p-0 mt-3 pt-3 list-none`;
const planStepClass = `${styles.planStep} flex g-2`;
const agentsTitleClass = `${styles.agentsTitle} mt-4 mb-3`;
const agentsListClass = `${styles.agentsList} grid g-3 m-0 p-0 list-none`;
const agentCardClass = `${styles.agentCard} p-4`;
const agentCardHeadClass = "flex j-between g-3";
const agentRoleClass = `${styles.agentRole} d-block mt-1`;
const agentActivityClass = `${styles.agentActivity} mt-3`;
const agentOutcomeClass = `${styles.agentOutcome} d-block mt-2`;
const agentDependencyClass = `${styles.agentDependency} d-block mt-3 truncate`;
const agentStatusClass = `${styles.agentStatus} flex a-start g-2`;
const documentListClass = `${styles.documentsList} grid g-3 m-0 p-0 list-none`;
const documentCardClass = `${styles.documentCard} grid g-3 p-4`;
const documentTitleClass = `${styles.documentTitle} flex a-start g-2`;
const documentNameClass = `${styles.documentName} d-block f-1 truncate`;
const documentMetaClass = `${styles.documentMeta} d-block mt-1 truncate`;
const documentNoteClass = `${styles.documentNote} mt-3 p-2`;
const resultsIntroClass = `${styles.resultsIntro} mb-4`;
const resultsListClass = `${styles.resultsList} grid g-3 m-0 p-0 list-none`;
const artifactButtonClass = `${styles.artifactButton} flex a-start g-3 p-4 w-100`;
const artifactContentClass = `${styles.artifactContent} mnh-0`;
const artifactMetaClass = `${styles.artifactMeta} d-block mt-1 mb-2`;
const artifactSummaryClass = `${styles.artifactSummary} d-block`;
const agentStatusMarkerClass = `${styles.agentStatusMarker} mt-2`;
const documentIconClass = `${styles.documentIcon} mt-1`;
const artifactIconClass = `${styles.artifactIcon} mt-1`;
const agentStatusClasses = {
  active: styles.agentStatusActive,
  completed: styles.agentStatusCompleted,
  waiting: styles.agentStatusWaiting,
  queued: styles.agentStatusQueued,
};
const documentStatusClasses = {
  uploaded: styles.documentStatusUploaded,
  verified: styles.documentStatusVerified,
  in_review: styles.documentStatusInReview,
  integration_required: styles.documentStatusIntegrationRequired,
  missing: styles.documentStatusMissing,
};

export function ContextView(props: ContextViewProps) {
  return (
    <section
      id={props.id}
      className={panelClass}
      role="tabpanel"
      aria-labelledby={props.labelledBy}
    >
      {renderPanelContent(props)}
    </section>
  );
}

function renderPanelContent(props: ContextViewProps) {
  switch (props.type) {
    case "agents":
      return <AgentsContent agentPlan={props.agentPlan} agents={props.agents} />;
    case "documents":
      return <DocumentsContent documents={props.documents} />;
    case "results":
      return (
        <ResultsContent
          artifacts={props.artifacts}
          onOpenArtifact={props.onOpenArtifact}
        />
      );
  }
}

function AgentsContent({ agentPlan, agents }: Pick<ContextViewProps & { type: "agents" }, "agentPlan" | "agents">) {
  return (
    <>
      <article className={planClass}>
        <p className={planTitleClass}>{copy.contextPanel.interpretedRequest}</p>
        <strong className={planRequestClass}>{agentPlan.interpretedRequest}</strong>
        <ol className={planStepsClass}>
          {agentPlan.steps.map((step, index) => (
            <li key={step} className={planStepClass}>
              <span className={styles.planStepIndex}>
                {String(index + 1).padStart(2, "0")}
              </span>
              {step}
            </li>
          ))}
        </ol>
      </article>
      <h2 className={agentsTitleClass}>{copy.contextPanel.activatedAgents}</h2>
      <ul className={agentsListClass}>
        {agents.map((agent) => (
          <li key={agent.name} className={agentCardClass}>
            <div className={agentCardHeadClass}>
              <div>
                <strong className={`${styles.agentName} d-block`}>{agent.name}</strong>
                <small className={agentRoleClass}>{agent.role}</small>
              </div>
              <em className={`${agentStatusClass} ${agentStatusClasses[agent.status]}`}>
                <i className={agentStatusMarkerClass} aria-hidden="true" />
                {copy.contextPanel.agentStatuses[agent.status]}
              </em>
            </div>
            <p className={agentActivityClass}>{agent.activity}</p>
            {agent.outcome ? <b className={agentOutcomeClass}>↳ {agent.outcome}</b> : null}
            {agent.dependsOn ? (
              <small className={agentDependencyClass}>
                {copy.contextPanel.dependsOn} {agent.dependsOn}
              </small>
            ) : null}
          </li>
        ))}
      </ul>
    </>
  );
}

function DocumentsContent({ documents }: Pick<ContextViewProps & { type: "documents" }, "documents">) {
  return (
    <ul className={documentListClass}>
      {documents.map((document) => (
        <li key={document.name} className={documentCardClass}>
          <FileText className={documentIconClass} aria-hidden="true" />
          <div className="mnh-0">
            <div className={documentTitleClass}>
              <strong className={documentNameClass}>{document.name}</strong>
              <em className={`${styles.documentStatus} ${documentStatusClasses[document.status]} nowrap`}>
                {copy.contextPanel.documentStatuses[document.status]}
              </em>
            </div>
            <small className={documentMetaClass}>
              {document.kind} · {document.uploadedAt}
            </small>
            {document.note ? <p className={documentNoteClass}>{document.note}</p> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

function ResultsContent({ artifacts, onOpenArtifact }: Pick<ContextViewProps & { type: "results" }, "artifacts" | "onOpenArtifact">) {
  return (
    <>
      <p className={resultsIntroClass}>{copy.contextPanel.resultsIntro}</p>
      <ul className={resultsListClass}>
        {artifacts.map((artifact) => (
          <li key={artifact.title}>
            <button
              className={artifactButtonClass}
              type="button"
              onClick={() => onOpenArtifact(artifact)}
            >
              <FileBox className={artifactIconClass} aria-hidden="true" />
              <span className={artifactContentClass}>
                <strong className={`${styles.artifactTitle} d-block`}>{artifact.title}</strong>
                <small className={artifactMetaClass}>
                  {artifact.title.toLowerCase().replaceAll(" ", " ")} · {artifact.updatedAt}
                </small>
                <em className={artifactSummaryClass}>{artifact.summary}</em>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
