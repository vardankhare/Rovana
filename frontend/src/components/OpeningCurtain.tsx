"use client";

import { useEffect, useState } from "react";

const HOLD_MS = 500;
const OPEN_MS = 850;

export function OpeningCurtain() {
  const [opening, setOpening] = useState(false);
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    const openTimer = window.setTimeout(() => setOpening(true), HOLD_MS);
    const revealTimer = window.setTimeout(() => {
      document.documentElement.dataset.introReveal = "true";
    }, HOLD_MS + OPEN_MS);
    const removeTimer = window.setTimeout(
      () => setVisible(false),
      HOLD_MS + OPEN_MS,
    );

    return () => {
      window.clearTimeout(openTimer);
      window.clearTimeout(revealTimer);
      window.clearTimeout(removeTimer);
    };
  }, []);

  if (!visible) return null;

  return (
    <div
      className={`opening-curtain${opening ? " is-opening" : ""}`}
      aria-hidden="true"
    >
      <div className="opening-curtain__panel opening-curtain__panel--top" />
      <div className="opening-curtain__panel opening-curtain__panel--bottom" />
      <div className="opening-curtain__seam" />
    </div>
  );
}
