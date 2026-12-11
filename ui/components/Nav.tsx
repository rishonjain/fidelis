"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Pill } from "@/components/ui";

const LINKS = [["/", "Product"], ["/cases", "Live demo"], ["/how-it-works", "How it works"], ["/evals", "Evals"], ["/admin", "Monitoring"]];

export default function Nav() {
  const path = usePathname();
  const [stats, setStats] = useState<{ llm: boolean; demo: boolean } | null>(null);
  useEffect(() => { api("/stats").then(setStats).catch(() => {}); }, []);
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));

  return (
    <header className="nav">
      <Link href="/" className="brand"><span className="logo" />Fidelis</Link>
      <nav>
        {LINKS.map(([href, label]) => (
          <Link key={href} href={href} className={active(href) ? "active" : ""}>{label}</Link>
        ))}
      </nav>
      {stats && (
        <Pill tone={stats.llm ? "good" : "neutral"} title={stats.llm ? "Local model online" : "Local model offline: rules-only mode"}>
          Model: {stats.llm ? "local LLM" : "rules-only"}
        </Pill>
      )}
    </header>
  );
}
