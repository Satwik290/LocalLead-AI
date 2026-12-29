import type { Metadata } from "next";
import { Barlow, IBM_Plex_Mono } from "next/font/google";
import "./globals.css";

const barlow = Barlow({
  variable: "--font-barlow",
  weight: ["400", "500", "600", "700", "800", "900"],
  subsets: ["latin"],
});
const plex = IBM_Plex_Mono({ variable: "--font-plex", weight: ["400", "600"], subsets: ["latin"] });

export const metadata: Metadata = {
  title: "LocalLead AI",
  description: "Find local businesses worth pitching, with the evidence for every claim.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${barlow.variable} ${plex.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
