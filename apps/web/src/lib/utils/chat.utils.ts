"use client";

import { copy } from "@/lib/i18n";
import { DemoAttachment, UseMessageComposerOptions } from "@/lib/types/ui.types";
import {
  type DragEvent,
  type FormEvent,
  useEffect,
  useRef,
  useState,
} from "react";

export function useMessageComposer({
  onSubmit,
  prefill = "",
  rows = 2,
}: UseMessageComposerOptions) {
  const [value, setValue] = useState(prefill);
  const [attachments, setAttachments] = useState<DemoAttachment[]>([]);
  const [notice, setNotice] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [dragging, setDragging] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;

    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(
      Math.max(textarea.scrollHeight, rows === 3 ? 96 : 56),
      expanded ? 360 : 190,
    )}px`;
  }, [expanded, rows, value]);

  function addAttachment(name: string = copy.composer.demoAttachmentName) {
    const type = name.split(".").pop()?.toUpperCase() ?? "PDF";

    setAttachments((current) => [
      ...current,
      {
        id: `${name}-${Date.now()}`,
        name,
        type,
        size: copy.composer.attachmentSize,
      },
    ]);
  }

  function removeAttachment(id: string) {
    setAttachments((current) => current.filter((item) => item.id !== id));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!value.trim()) {
      setNotice(copy.composer.emptyRequest);
      return;
    }

    onSubmit?.(value.trim(), attachments);
    if (!onSubmit) setNotice(copy.composer.localDemoNotice);

    setValue("");
    setAttachments([]);
  }

  function handleDrop(event: DragEvent<HTMLFormElement>) {
    event.preventDefault();
    setDragging(false);

    const files = Array.from(event.dataTransfer.files);
    if (files.length) files.forEach((file) => addAttachment(file.name));
    else addAttachment();
  }

  return {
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
  };
}