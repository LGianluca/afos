"use client";

import styles from "./messageComposer.module.scss";
import { ArrowUp, Maximize2, Minimize2, Paperclip, Plus } from "lucide-react";
import { copy } from "@/lib/i18n";
import { useMessageComposer } from "@/utils/chat.utils";
import { MessageComposerProps } from "@/lib/types/ui.types";

const composerClass = `${styles.composer} w-100 mnh-0 m-0 p-5`;
const homeComposerClass = `${styles.home} mt-6 p-4`;
const draggingComposerClass = styles.dragging;
const textareaClass = `${styles.textarea} w-100`;
const homeTextareaClass = `${styles.textarea} ${styles.homeTextarea} py-3 px-4`;
const attachmentsClass = `${styles.attachments} f-row f-wrap g-3 mb-3 p-0`;
const attachmentClass = `${styles.attachment} f-row a-center g-3 p-3 mxw-100`;
const attachmentTypeClass = styles.attachmentType;
const attachmentNameClass = `${styles.attachmentName} o-hidden`;
const attachmentSizeClass = styles.attachmentSize;
const attachmentRemoveClass = `${styles.attachmentRemove} p-0`;
const suggestionsClass = "f-row f-wrap g-3 py-3 px-1";
const suggestionButtonClass = `${styles.suggestionButton} py-2 px-3`;
const actionsClass = "f-row a-center j-between mt-2";
const toolsClass = "f-row a-center g-1";
const toolButtonClass = `${styles.toolButton} grid p-center`;
const toolIconClass = styles.toolIcon;
const fileLimitsClass = `${styles.fileLimits} ml-3`;
const homeFileLimitsClass = styles.homeFileLimits;
const submitClass = `${styles.submit} grid p-center p-0`;
const submitIconClass = styles.submitIcon;
const submitDisabledClass = styles.submitDisabled;
const noticeClass = `${styles.notice} mt-3`;

export function MessageComposer({
  actionLabel,
  id,
  label,
  rows = 2,
  suggestions,
  prefill = "",
  variant = "default",
  onSubmit,
}: MessageComposerProps) {
  const {
    addAttachment,
    attachments,
    dragging,
    expanded,
    handleDrop,
    handleSubmit,
    notice,
    removeAttachment,
    setDragging,
    setExpanded,
    setValue,
    textareaRef,
    value,
  } = useMessageComposer({ onSubmit, prefill, rows });

  return (
    <>
      <form
        className={`${composerClass}${
          variant === "home" ? ` ${homeComposerClass}` : ""
        }${dragging ? ` ${draggingComposerClass}` : ""}`}
        onSubmit={handleSubmit}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        {attachments.length ? (
          <ul
            className={attachmentsClass}
            aria-label={copy.composer.attachedDocuments}
          >
            {attachments.map((attachment) => (
              <li key={attachment.id} className={attachmentClass}>
                <span className={attachmentTypeClass}>{attachment.type}</span>
                <strong className={attachmentNameClass}>{attachment.name}</strong>
                <small className={attachmentSizeClass}>{attachment.size}</small>
                <button
                  className={attachmentRemoveClass}
                  type="button"
                  onClick={() =>
                    removeAttachment(attachment.id)
                  }
                  aria-label={copy.composer.removeAttachment(attachment.name)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <label className="sr-only" htmlFor={id}>
          {label}
        </label>
        <textarea
          className={`w-100 ${variant === "home" ? homeTextareaClass : textareaClass}`}
          ref={textareaRef}
          id={id}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder={
            rows === 3
              ? copy.composer.homePlaceholder
              : copy.composer.placeholder
          }
          rows={rows}
        />
        {suggestions?.length ? (
          <div className={suggestionsClass} aria-label={copy.composer.suggestions}>
            {suggestions.map((suggestion) => (
              <button
                key={suggestion}
                className={suggestionButtonClass}
                type="button"
                onClick={() => setValue(suggestion)}
              >
                {suggestion}
              </button>
            ))}
          </div>
        ) : null}
        <div className={actionsClass}>
          <div className={toolsClass}>
            <button
              className={toolButtonClass}
              type="button"
              onClick={() => addAttachment()}
              data-tooltip={copy.composer.attachDocument}
              aria-label={copy.composer.attachDocument}
            >
              <Paperclip className={toolIconClass} aria-hidden="true" />
            </button>
            <button
              className={toolButtonClass}
              type="button"
              data-tooltip={copy.composer.newAnalysis}
              aria-label={copy.composer.newAnalysis}
            >
              <Plus className={toolIconClass} aria-hidden="true" />
            </button>
            <button
              className={toolButtonClass}
              type="button"
              onClick={() => setExpanded((current) => !current)}
              data-tooltip={expanded ? copy.composer.collapse : copy.composer.expand}
              aria-label={expanded ? copy.composer.collapse : copy.composer.expand}
            >
              {expanded ? (
                <Minimize2 className={toolIconClass} aria-hidden="true" />
              ) : (
                <Maximize2 className={toolIconClass} aria-hidden="true" />
              )}
            </button>
            <small
              className={`${fileLimitsClass}${
                variant === "home" ? ` ${homeFileLimitsClass}` : ""
              }`}
            >
              {copy.composer.fileLimits}
            </small>
          </div>
          <button
            className={`${submitClass}${
              !value.trim() ? ` ${submitDisabledClass}` : ""
            }`}
            type="submit"
            disabled={!value.trim()}
            data-tooltip={actionLabel}
            aria-label={actionLabel}
          >
            <ArrowUp className={submitIconClass} aria-hidden="true" />
          </button>
        </div>
      </form>
      {notice ? (
        <p className={noticeClass} role="status">
          {notice}
        </p>
      ) : null}
    </>
  );
}
