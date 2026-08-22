import type { MessageProps } from "@/lib/types/mock.types";

import { copy } from "@/lib/i18n";
import { CheckCircle2, Circle, FileText, Sparkles } from "lucide-react";

import styles from "./message.module.scss";

/** Styles Config **/
const messageHeaderClass = "f-row a-center j-between g-4";
const messageListClass = `${styles.list} grid g-3 mt-4 p-0`;
const messageListItemClass = "f-row a-center g-3";
const messageClass = `${styles.message} mt-5 p-5`;
const metaClass = `${styles.meta} ifa-center g-2 uppercase`;
const titleClass = `${styles.title} m-0`;
const textClass = "m-0";
const requestMessageClass = `${messageClass} ${styles.request}`;
const artifactMessageClass = `${messageClass} ${styles.artifact} f-row a-start j-between g-4`;
const metaIconClass = styles.metaIcon;
const metricsClass = `${styles.metrics} grid my-5 o-hidden`;
const metricClass = `${styles.metric} p-4`;
const metricLabelClass = styles.metricLabel;
const metricValueClass = `${styles.metricValue} mt-2`;
const noteClass = `${styles.note} m-0`;
const requestMarkClass = styles.requestMark;
const checklistIconClass = styles.checklistIcon;
const tableScrollClass = "ox-auto mt-3";
const tableContentClass = `${styles.tableContent} w-100`;
const tableHeaderClass = `${styles.tableHeader} py-3 px-2`;
const tableCellClass = `${styles.tableCell} py-3 px-2`;
const documentContentClass = "f-row a-start g-4 mt-3";
const documentIconClass = `${styles.documentIcon} mt-1`;
const documentCopyClass = "m-0";
const documentTitleClass = `${styles.documentTitle} d-block`;
const documentNoteClass = `${styles.documentNote} d-block mt-2`;
const actionsClass = "f-row f-wrap g-3 mt-5";
const actionButtonClass = "ui-button";
const artifactIconClass = `${styles.artifactIcon} mt-1`;
const artifactContentClass = "f-1";
const artifactTitleClass = `${styles.title} mt-1`;
const artifactNoteClass = `${styles.artifactNote} m-0`;
const artifactButtonClass = "ui-button ui-button--accent";

export function Message({
  message,
  onOpenArtifact,
}: {
  message: MessageProps;
  onOpenArtifact: (artifact: { title: string; summary: string }) => void;
}) {
  if (message.kind === "text")
    return <p className={textClass}>{message.text}</p>;
  if (message.kind === "result")
    return (
      <section className={messageClass}>
        <header className={messageHeaderClass}>
          <h3 className={titleClass}>{message.title}</h3>
          <span className={metaClass}>
            <Sparkles className={metaIconClass} aria-hidden="true" />
            {message.status ?? copy.messages.inProgress}
          </span>
        </header>
        <dl className={metricsClass}>
          {message.metrics.map((metric) => (
            <div key={metric.label} className={metricClass}>
              <dt className={metricLabelClass}>{metric.label}</dt>
              <dd className={metricValueClass}>{metric.value}</dd>
            </div>
          ))}
        </dl>
        <p className={noteClass}>{message.note}</p>
      </section>
    );
  if (message.kind === "request")
    return (
      <section className={requestMessageClass}>
        <header className={messageHeaderClass}>
          <h3 className={titleClass}>{message.title}</h3>
        </header>
        <ol className={messageListClass}>
          {message.questions.map((question) => (
            <li key={question} className={messageListItemClass}>
              <span className={requestMarkClass}>?</span>
              {question}
            </li>
          ))}
        </ol>
      </section>
    );
  if (message.kind === "checklist")
    return (
      <section className={messageClass}>
        <header className={messageHeaderClass}>
          <h3 className={titleClass}>{message.title}</h3>
        </header>
        <ul className={messageListClass}>
          {message.items.map((item) => (
            <li key={item.label} className={messageListItemClass}>
              {item.done ? (
                <CheckCircle2
                  className={checklistIconClass}
                  aria-hidden="true"
                />
              ) : (
                <Circle className={checklistIconClass} aria-hidden="true" />
              )}
              {item.label}
            </li>
          ))}
        </ul>
      </section>
    );
  if (message.kind === "table")
    return (
      <section className={messageClass}>
        <header className={messageHeaderClass}>
          <span className={metaClass}>{copy.messages.comparison}</span>
          <h3 className={titleClass}>{message.title}</h3>
        </header>
        <div className={tableScrollClass}>
          <table className={tableContentClass}>
            <thead>
              <tr>
                {message.columns.map((column) => (
                  <th key={column} className={tableHeaderClass}>
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {message.rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {row.map((cell, cellIndex) => (
                    <td key={cellIndex} className={tableCellClass}>
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    );
  if (message.kind === "document")
    return (
      <section className={messageClass}>
        <header className={messageHeaderClass}>
          <h3 className={titleClass}>{message.title}</h3>
        </header>
        <div className={documentContentClass}>
          <FileText className={documentIconClass} aria-hidden="true" />
          <p className={documentCopyClass}>
            <strong className={documentTitleClass}>{message.name}</strong>
            <span className={documentNoteClass}>{message.note}</span>
          </p>
        </div>
      </section>
    );
  if (message.kind === "actions")
    return (
      <div className={actionsClass}>
        {message.actions.map((action) => (
          <button type="button" key={action} className={actionButtonClass}>
            {action}
          </button>
        ))}
      </div>
    );
  return (
    <section className={artifactMessageClass}>
      <div className="f-row gx-3 a-start">
        <FileText className={artifactIconClass} aria-hidden="true" />
        <div className={artifactContentClass}>
          <small className={metaClass}>{copy.messages.resultAvailable}</small>
          <h3 className={artifactTitleClass}>{message.title}</h3>
          <p className={artifactNoteClass}>{message.summary}</p>
        </div>
      </div>
      <button
        type="button"
        className={artifactButtonClass}
        onClick={() =>
          onOpenArtifact({ title: message.title, summary: message.summary })
        }
      >
        {copy.messages.open}
      </button>
    </section>
  );
}
