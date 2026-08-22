import { GenericPageCopy } from "./types.utils";

export const APP_CONFIG = {
  name: "AFOS",
  company: "Yepa Research",
  logo: {
    light: "/assets/logos/yepaBlack.svg",
    dark: "/assets/logos/yepaWhite.svg",
  },
  attribution: "AFOS — A Yepa Research product",
  locale: "it",
  themeStorageKey: "afos-theme",
} as const;

export const EXPLORE: GenericPageCopy = {
  eyebrow: "AI workspace per la finanza agevolata",
  title: "Un team di Agenti AI per la Finanza Agevolata.",
  subtitle:
    "AFOS coordina un team di 9 agenti con competenze specializzate in finanza agevolata per cercare opportunità, interpretare le misure, verificare l'ammissibilità e accompagnare ogni progetto nel tempo. Tu chiedi ad AFOS, al resto ci pensa il team.",
};
