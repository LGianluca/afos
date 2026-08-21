import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Geist, Geist_Mono } from "next/font/google";

import "@/styles/accessibility.scss";
import "@/styles/colors.scss";
import "@/styles/core.scss";
import "@/styles/display.scss";
import "@/styles/flex.scss";
import "@/styles/globals.scss";
import "@/styles/height.scss";
import "@/styles/interactions.scss";
import "@/styles/max-height.scss";
import "@/styles/max-width.scss";
import "@/styles/min-height.scss";
import "@/styles/min-width.scss";
import "@/styles/overflow.scss";
import "@/styles/placement.scss";
import "@/styles/position.scss";
import "@/styles/spacing.scss";
import "@/styles/text.scss";
import "@/styles/variables.scss";
import "@/styles/width.scss";
import "@/styles/radius.scss";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: `AFOS — Finanza agevolata`,
  description: "Workspace dimostrativo per la finanza agevolata.",
};


export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="it" className={`${geistSans.variable} ${geistMono.variable}`} suppressHydrationWarning>
      <head>AFOS | Workspace per la finanza agevolata</head>
      <body>{children}</body>
    </html>
  );
}
