import type { Metadata } from "next";
import { IBM_Plex_Mono, Inter } from "next/font/google";
import { HelpWidget } from "@/components/help-widget";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

const plex = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex",
});

export const metadata: Metadata = {
  title: "Arbio | Guest care",
  description:
    "Furnished apartments across Europe. The help button settles what it can. The desk takes the rest, with the case already understood.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${inter.variable} ${plex.variable} h-full antialiased`}>
      <body className="min-h-full bg-white text-ink">
        {children}
        <HelpWidget />
      </body>
    </html>
  );
}
