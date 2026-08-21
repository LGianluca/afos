import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Geist, Geist_Mono } from "next/font/google";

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
