"use client";
import { useEffect, useRef, useState } from "react";
import type { Tone } from "@/lib/api";

export function Pill({ tone = "neutral", children, title }: { tone?: Tone; children: React.ReactNode; title?: string }) {
  return <span className={`pill ${tone}`} title={title}><i />{children}</span>;
}

export function Avatar({ name, size = 40 }: { name: string; size?: number }) {
  const ini = name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  return <span className="avatar" style={{ width: size, height: size }}>{ini}</span>;
}

/** Horizontal level bar with an optional policy-limit marker. value and limit are 0..1 of the scale. */
export function Meter({ value, limit, hot, scale, big }:
  { value: number | null; limit?: number; hot?: boolean; scale?: [string, string, string]; big?: boolean }) {
  const target = Math.max(0, Math.min(1, value ?? 0)) * 100;
  const [shown, setShown] = useState(false); // fill grows from 0 the first time the bar appears
  useEffect(() => { const id = setTimeout(() => setShown(true), 80); return () => clearTimeout(id); }, []);
  const w = shown ? target : 0;
  return (
    <div>
      <div className={`meter ${big ? "big" : ""}`}>
        <div className={`meter-fill ${hot ? "hot" : ""}`} style={{ width: `${w}%` }} />
        {limit != null && <div className="meter-limit" style={{ left: `${Math.min(1, limit) * 100}%` }} title="Policy limit" />}
      </div>
      {scale && <div className="meter-scale"><span>{scale[0]}</span><span>{scale[1]}</span><span>{scale[2]}</span></div>}
    </div>
  );
}

/** Animates a number from 0 when it first appears. */
export function CountUp({ value, format = (n: number) => String(Math.round(n)) }: { value: number; format?: (n: number) => string }) {
  const [n, setN] = useState(0);
  const start = useRef<number | null>(null);
  useEffect(() => {
    let raf = 0;
    start.current = null;
    const step = (t: number) => {
      if (start.current == null) start.current = t;
      const p = Math.min(1, (t - start.current) / 900);
      setN(value * (1 - Math.pow(1 - p, 3)));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return <>{format(n)}</>;
}

export function Stat({ label, value, sub, onClick, active, children }:
  { label: string; value: React.ReactNode; sub?: React.ReactNode; onClick?: () => void; active?: boolean; children?: React.ReactNode }) {
  return (
    <div className={`stat ${onClick ? "clickable" : ""} ${active ? "active" : ""}`} onClick={onClick}
         role={onClick ? "button" : undefined} tabIndex={onClick ? 0 : undefined}
         onKeyDown={(e) => { if (onClick && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onClick(); } }}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
      {children}
    </div>
  );
}
