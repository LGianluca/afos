import { copy } from "@/lib/i18n";
import type { MessageProps } from "@/lib/types/ui.types";
import type { GovernedPreEligibilityOutcome } from "@/lib/types/api/preEligibility.types";

const aggregateLabels = {
  ELIGIBLE: "Ammissibile",
  NOT_ELIGIBLE: "Non ammissibile",
  NOT_DETERMINABLE: "Non determinabile",
} as const;

export function preEligibilityOutcomeToMessages(
  outcome: GovernedPreEligibilityOutcome,
): MessageProps[] {
  if (outcome.status === "BLOCKED") {
    return [
      { kind: "result", title: copy.preEligibility.blockedTitle, status: "Bloccata", note: copy.preEligibility.blockedNote, metrics: [] },
    ];
  }

  if (outcome.status === "NOT_FOUND") {
    return [
      { kind: "result", title: copy.preEligibility.notFoundTitle, status: "Non disponibile", note: copy.preEligibility.notFoundNote, metrics: [] },
    ];
  }

  const { dossier, evaluation } = outcome;
  const openRequirements = dossier.requirements.filter(
    (requirement) =>
      requirement.operational_classification === "INFORMATION_REQUIRED" ||
      requirement.operational_classification === "CONFLICT_REQUIRES_REVIEW" ||
      requirement.operational_classification === "NOT_SATISFIED",
  );

  const messages: MessageProps[] = [
    {
      kind: "result",
      title: copy.preEligibility.completedTitle,
      status: aggregateLabels[evaluation.aggregate_state],
      note: copy.preEligibility.completedNote,
      metrics: [
        { label: copy.preEligibility.requirementsChecked, value: String(dossier.total_rules) },
        { label: copy.preEligibility.requirementsSatisfied, value: String(dossier.counts.passed) },
        { label: copy.preEligibility.informationRequired, value: String(dossier.counts.unknown) },
        { label: copy.preEligibility.conflicts, value: String(dossier.counts.conflict) },
      ],
    },
  ];

  if (openRequirements.length) {
    messages.push({
      kind: "checklist",
      title: copy.preEligibility.nextActions,
      items: openRequirements.map((requirement) => ({
        label: requirement.message,
        done: false,
      })),
    });
  }

  messages.push({
    kind: "artifact",
    title: copy.preEligibility.dossierTitle,
    summary: copy.preEligibility.dossierSummary,
  });

  return messages;
}
