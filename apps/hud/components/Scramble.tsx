"use client";

import gsap from "gsap";
import { useEffect, useRef } from "react";

const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/<>_#";

/** Decodes text in place with a short glyph scramble whenever it changes. Static under reduced motion. */
export default function Scramble({ text, reduced, className = "" }: { text: string; reduced: boolean; className?: string }) {
  const el = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const node = el.current;
    if (!node) return;
    if (reduced) {
      node.textContent = text;
      return;
    }
    const state = { p: 0 };
    const tween = gsap.to(state, {
      p: 1,
      duration: 0.7,
      ease: "power2.out",
      onUpdate: () => {
        const n = Math.floor(state.p * text.length);
        let out = text.slice(0, n);
        for (let i = n; i < text.length; i++) out += text[i] === " " ? " " : GLYPHS[(Math.random() * GLYPHS.length) | 0];
        node.textContent = out;
      },
      onComplete: () => {
        node.textContent = text;
      },
    });
    return () => {
      tween.kill();
    };
  }, [text, reduced]);
  return (
    <span ref={el} className={className} aria-label={text}>
      {text}
    </span>
  );
}
