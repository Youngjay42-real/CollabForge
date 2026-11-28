"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Moon, Sun } from "lucide-react";

export function ThemeToggle() {
  const [dark, setDark] = useState(true);
  useEffect(() => { setDark(document.documentElement.dataset.theme !== "light"); }, []);
  return <button className="theme-toggle" aria-label={dark ? "Switch to light mode" : "Switch to dark mode"} onClick={() => {
    const next = !dark;
    setDark(next);
    document.documentElement.dataset.theme = next ? "dark" : "light";
    try { localStorage.setItem("collabforge:theme", next ? "dark" : "light"); } catch { /* Storage can be disabled. */ }
  }}>{dark ? <Sun size={19} /> : <Moon size={19} />}</button>;
}

export function useScrollReveal(path: string) {
  useEffect(() => {
    const root = document.querySelector("main");
    if (!root) return;
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const seen = new Set<Element>();
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-revealed");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.08, rootMargin: "0px 0px -24px 0px" });
    const scan = () => {
      root.querySelectorAll<HTMLElement>(".hero-content, .hero-art, .stats-strip, .section-heading, .toolbar, .project-card, .bottom-callout, .page-intro, .panel, .dashboard-stats, .empty").forEach((node, i) => {
        if (seen.has(node)) return;
        seen.add(node);
        node.style.setProperty("--reveal-delay", `${Math.min(i % 3, 2) * 70}ms`);
        node.classList.add("reveal-item");
        if (media.matches) node.classList.add("is-revealed");
        else observer.observe(node);
      });
    };
    scan();
    const mutation = new MutationObserver(scan);
    mutation.observe(root, { childList: true, subtree: true });
    const reduce = () => { if (media.matches) seen.forEach(node => node.classList.add("is-revealed")); };
    media.addEventListener("change", reduce);
    return () => {
      observer.disconnect(); mutation.disconnect(); media.removeEventListener("change", reduce);
      seen.forEach(node => node.classList.remove("reveal-item", "is-revealed"));
    };
  }, [path]);
}

export function InteractiveHero({ children }: { children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0;
    let drag: { node: HTMLElement; x: number; y: number; pointer: number } | null = null;
    const move = (event: PointerEvent) => {
      if (event.pointerType !== "mouse" || media.matches) return;
      const bounds = el.getBoundingClientRect();
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        el.style.setProperty("--pointer-x", `${((event.clientX - bounds.left) / bounds.width - .5) * 24}px`);
        el.style.setProperty("--pointer-y", `${((event.clientY - bounds.top) / bounds.height - .5) * 20}px`);
        if (drag) {
          drag.node.style.setProperty("--drag-x", `${Math.max(-65, Math.min(65, event.clientX - drag.x))}px`);
          drag.node.style.setProperty("--drag-y", `${Math.max(-55, Math.min(55, event.clientY - drag.y))}px`);
        }
      });
    };
    const release = () => {
      cancelAnimationFrame(frame);
      if (drag) {
        drag.node.style.setProperty("--drag-x", "0px");
        drag.node.style.setProperty("--drag-y", "0px");
        drag.node.classList.remove("is-dragging");
        if (el.hasPointerCapture(drag.pointer)) el.releasePointerCapture(drag.pointer);
        drag = null;
      }
    };
    const reset = () => { if (!drag) { cancelAnimationFrame(frame); el.style.setProperty("--pointer-x", "0px"); el.style.setProperty("--pointer-y", "0px"); } };
    const down = (event: PointerEvent) => {
      if (event.pointerType !== "mouse" || event.button !== 0 || media.matches) return;
      const node = (event.target as HTMLElement).closest<HTMLElement>(".idea-card, .floating-pill, .art-star");
      if (!node) return;
      drag = { node, x: event.clientX, y: event.clientY, pointer: event.pointerId };
      node.classList.add("is-dragging"); el.setPointerCapture(event.pointerId); event.preventDefault();
    };
    const stopMotion = () => { if (media.matches) { release(); reset(); } };
    el.addEventListener("pointermove", move); el.addEventListener("pointerdown", down);
    el.addEventListener("pointerup", release); el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release); el.addEventListener("pointerleave", reset);
    media.addEventListener("change", stopMotion);
    return () => {
      release(); cancelAnimationFrame(frame);
      el.removeEventListener("pointermove", move); el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointerup", release); el.removeEventListener("pointercancel", release);
      el.removeEventListener("lostpointercapture", release); el.removeEventListener("pointerleave", reset);
      media.removeEventListener("change", stopMotion);
    };
  }, []);
  return <div ref={root} className="hero-art interactive-hero" aria-hidden="true">{children}</div>;
}
