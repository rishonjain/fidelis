"use client";
import { useEffect, useState, type RefObject } from "react";

const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Headline that fades and un-blurs word by word. Wrap each line; give later lines a higher `start`. */
export function Words({ children, start = 0 }: { children: string; start?: number }) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (reduced()) return setOn(true);
    const id = setTimeout(() => setOn(true), 60); // a timer, not rAF: still fires in a background tab
    return () => clearTimeout(id);
  }, []);
  return (
    <>
      {children.split(" ").map((w, i) => (
        <span key={i} aria-hidden className={`word ${on ? "" : "word-hide"}`} style={{ transitionDelay: `${(start + i) * 70}ms` }}>
          {w}{" "}
        </span>
      ))}
    </>
  );
}

/**
 * Fade-and-rise on scroll for every element matching `selector`, staggered among its siblings.
 * Elements already on screen are left alone, so nothing is ever hidden that the visitor can't scroll to.
 * `introSelector` elements (the hero) animate in once on load instead, after the headline.
 */
export function useScrollReveal(selector: string, introSelector?: string, opts: { ready?: boolean; base?: number } = {}) {
  const { ready = true, base = 450 } = opts; // ready: wait for data; base: ms before the first intro element
  useEffect(() => {
    if (reduced() || !ready) return;
    const all = selector ? [...document.querySelectorAll<HTMLElement>(selector)] : [];
    const below = all.filter((el) => el.getBoundingClientRect().top > window.innerHeight * 0.9);
    const arm = (el: HTMLElement, delay: number) => { el.classList.add("rv", "rv-hide"); el.style.setProperty("--d", `${delay}ms`); };
    const done = (el: HTMLElement) => setTimeout(() => { el.classList.remove("rv"); el.style.removeProperty("--d"); }, 1400);

    below.forEach((el) => arm(el, below.filter((s) => s.parentElement === el.parentElement).indexOf(el) * 80));
    // a scroll check rather than IntersectionObserver: it also reveals what a fast scroll or anchor jump skipped past
    let pending = [...below], raf = 0;
    const check = () => {
      raf = 0;
      pending = pending.filter((el) => {
        if (el.getBoundingClientRect().top > window.innerHeight * 0.92) return true;
        el.classList.remove("rv-hide");
        done(el);
        return false;
      });
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(check); };
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);

    const intro = introSelector ? [...document.querySelectorAll<HTMLElement>(introSelector)] : [];
    intro.forEach((el, i) => arm(el, base + i * 90));
    const t = setTimeout(() => intro.forEach((el) => { el.classList.remove("rv-hide"); done(el); }), 60);

    return () => {
      clearTimeout(t);
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      [...below, ...intro].forEach((el) => { el.classList.remove("rv", "rv-hide"); el.style.removeProperty("--d"); });
    };
  }, [selector, introSelector, ready, base]);
}

/** 0 to 1: how far the viewport's reading line has travelled down the element. */
export function useScrollProgress(ref: RefObject<HTMLElement | null>) {
  const [p, setP] = useState(0);
  useEffect(() => {
    let raf = 0;
    const update = () => {
      raf = 0;
      const el = ref.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      setP(Math.max(0, Math.min(1, (window.innerHeight * 0.6 - r.top) / r.height)));
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => { window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); cancelAnimationFrame(raf); };
  }, [ref]);
  return reduced() ? 1 : p;
}

/** Slow strip of short phrases, repeated so the loop has no seam. */
export function Marquee({ items }: { items: string[] }) {
  const row = (
    <ul aria-hidden>
      {items.map((t) => <li key={t}><i />{t}</li>)}
    </ul>
  );
  return <div className="marquee" role="presentation"><div className="marquee-track">{row}{row}</div></div>;
}
