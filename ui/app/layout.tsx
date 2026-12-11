import "./globals.css";
import { Geist, Geist_Mono, Newsreader } from "next/font/google";
import Nav from "@/components/Nav";

const sans = Geist({ subsets: ["latin"], variable: "--font-sans" });
const mono = Geist_Mono({ subsets: ["latin"], variable: "--font-mono" });
const serif = Newsreader({ subsets: ["latin"], variable: "--font-serif" });

export const metadata = {
  title: "Fidelis — AI pre-underwriting showcase",
  description: "Reads Indian bank statements and bureau reports, computes FOIR, flags risk and cites every number.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} ${serif.variable}`}>
      <body>
        <Nav />
        <div className="strip"><span className="tag">DEMO</span>Every person, bank and number here is synthetic. The system prepares files; officers decide.{process.env.NEXT_PUBLIC_STATIC === "1" && " This site is a read-only recording of the live app."}</div>
        <main>{children}</main>
        <footer className="footer">
          Showcase project · all people, banks and numbers are synthetic · the system prepares files, officers decide
        </footer>
      </body>
    </html>
  );
}
