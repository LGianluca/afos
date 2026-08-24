import { copy } from "@/lib/i18n";
import { APP_CONFIG } from "@/utils/const.utils";
import styles from "./agentOrgChart.module.scss";

export function AgentOrgChart() {
  const chartClass = `${styles.chart} relative o-hidden`;
  const headerClass = `${styles.header} flex j-between g-5`;
  const eyebrowClass = styles.eyebrow;
  const orchestratorClass = `${styles.orchestrator} flex p-5`;
  const stageClass = `${styles.stage} uppercase`;
  const specialistsClass = `${styles.specialists} grid`;
  const outputsClass = `${styles.outputs} grid`;

  return (
    <section className={chartClass} aria-labelledby="team-title">
      <header className={headerClass}>
        <div>
          <p className={eyebrowClass}>{copy.orgChart.eyebrow}</p>
          <h2 id="team-title">{copy.orgChart.title}</h2>
        </div>
        <p className="uppercase">{copy.orgChart.flow}</p>
      </header>
      <div className={`${styles.input} mxw-100`}>{copy.orgChart.userRequest}</div>
      <div className={styles.connector} aria-hidden="true" />
      <article className={orchestratorClass}>
        <span aria-hidden="true">{APP_CONFIG.name.slice(0, 2)}</span>
        <div>
          <small className="uppercase">{copy.orgChart.layer}</small>
          <strong>{copy.orgChart.orchestrator}</strong>
          <p>{copy.orgChart.orchestratorDescription}</p>
        </div>
      </article>
      <div
        className={`${styles.connector} ${styles.connectorWide}`}
        aria-hidden="true"
      />
      <p className={stageClass}>{copy.orgChart.processingStage}</p>
      <ul className={specialistsClass}>
        {copy.agents.map((agent) => (
          <li key={agent.name} className="flex">
            <span aria-hidden="true">✦</span>
            <div>
              <strong>{agent.name}</strong>
              <p>{agent.short}</p>
            </div>
          </li>
        ))}
      </ul>
      <div className={styles.connector} aria-hidden="true" />
      <p className={stageClass}>{copy.orgChart.outputStage}</p>
      <ul className={outputsClass}>
        {copy.orgChart.outputs.map((output) => (
          <li key={output.name}>
            <small className="uppercase">{copy.orgChart.outputLabel}</small>
            <strong>{output.name}</strong>
            <p>{output.description}</p>
          </li>
        ))}
      </ul>
      <p className={styles.scopeNote}>{copy.orgChart.scopeNote}</p>
    </section>
  );
}
