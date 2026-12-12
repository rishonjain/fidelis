"use client";
import Logo from "./Logo";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, peek, STATIC } from "@/lib/api";
import { Pill } from "@/components/ui";

const LINKS = [["/", "Product"], ["/try", "Try it"], ["/cases", "Demo"], ["/how-it-works", "How it works"], ["/evals", "Evals"], ["/admin", "Monitoring"]];

export default function Nav() {
  const path = usePathname();
  const [stats, setStats] = useState<{ llm: boolean; demo: boolean } | null>(() => peek("/stats") ?? null);
  useEffect(() => { api("/stats").then(setStats).catch(() => {}); }, []);
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));

  return (
    <header className="nav">
      <Link href="/" className="brand"><Logo size={28} />Fidelis</Link>
      <nav>
        {LINKS.map(([href, label]) => (
          <Link key={href} href={href} className={active(href) ? "active" : ""}>{label}</Link>
        ))}
      </nav>
      {STATIC && <Pill tone="info">Read-only showcase</Pill>}
      {stats && !STATIC && (
        <Pill tone={stats.llm ? "good" : "neutral"} title={stats.llm ? "Language model online" : "Language model off: rules-only mode"}>
          Model: {stats.llm ? "LLM on" : "rules-only"}
        </Pill>
      )}
    </header>
  );
}
