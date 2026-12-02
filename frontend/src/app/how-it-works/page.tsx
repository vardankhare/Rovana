"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Header } from "@/components/Header";
import {
  LAST_UPDATED_CONTENT_DATE,
  SITE_FAQ_ITEMS,
  parseFaqIndexFromSearch,
} from "@/utils/siteEnhancements";
import { ArrowRight, ChevronDown } from "lucide-react";

const PILLARS = [
  {
    step: "01",
    title: "Spatial bearing and corridor filtering",
    body: "The matching engine compares travel bearings between pickup and drop-off vectors. Requests exceeding directional thresholds are filtered out before route sequencing.",
    rule: "Bearing alignment & spatial corridor overlap",
  },
  {
    step: "02",
    title: "Precedence-constrained stop sequencing",
    body: "For compatible riders, valid pickup and drop-off permutations are evaluated under the strict rule that each passenger pickup precedes their drop-off.",
    rule: "Pick(Passenger) < Drop(Passenger)",
  },
  {
    step: "03",
    title: "Detour tolerance enforcement",
    body: "Each passenger specifies a maximum detour allowance. Match offers are proposed only when the additional distance remains within every participant threshold.",
    rule: "Added detour <= Configured max detour",
  },
  {
    step: "04",
    title: "Reconciled fare allocation",
    body: "Pooled fares are allocated proportionally across solo travel distances with detour credits, ensuring individual allocations sum exactly to the trip total.",
    rule: "Sum(Passenger shares) = Total pooled fare",
  },
];

export default function HowItWorksPage() {
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const requestedIdx = parseFaqIndexFromSearch(
      window.location.search,
      SITE_FAQ_ITEMS.length
    );
    if (requestedIdx === null) return;
    const frame = window.requestAnimationFrame(() => {
      setOpenFaq(requestedIdx);
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  return (
    <div className="space-y-12 text-[#111312]">
      <div>
        <Header
          title="How Rovana Works"
          subtitle="Route corridor matching, precedence-constrained stop sequencing, verification gates, and shared fare allocation."
        />
        <p className="text-xs text-[#6E7571] mt-2">
          Last updated: <time dateTime="2026-11-27">{LAST_UPDATED_CONTENT_DATE}</time>
        </p>
      </div>

      <section className="surface-card p-6 sm:p-8 space-y-3">
        <span className="inline-block px-2.5 py-1 rounded-md bg-[#ECF3F0] text-[#14533C] text-xs font-semibold">
          Matching architecture
        </span>
        <h2 className="text-2xl font-bold text-[#111312]">
          Explainable coordination for urban shared cabs
        </h2>
        <p className="text-sm text-[#4B524E] leading-relaxed max-w-2xl">
          Instead of opaque pricing or rigid fixed bus lines, Rovana coordinates point-to-point pickups along overlapping corridors with predictable detour bounds.
        </p>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {PILLARS.map((item) => (
          <div key={item.step} className="surface-card p-6 space-y-3">
            <span className="text-xs font-semibold text-[#14533C] block">
              {item.step}
            </span>
            <h3 className="text-base font-bold text-[#111312]">{item.title}</h3>
            <p className="text-sm text-[#4B524E] leading-relaxed">{item.body}</p>
            <div className="rounded-lg bg-[#F7F7F5] px-3 py-2 text-xs text-[#4B524E] font-mono border border-[#E2E4E0]">
              {item.rule}
            </div>
          </div>
        ))}
      </section>

      <section id="faq" className="surface-card p-6 sm:p-8 space-y-4">
        <h3 className="text-lg font-bold text-[#111312]">
          Frequently asked questions
        </h3>
        <div className="divide-y divide-[#E2E4E0] border border-[#E2E4E0] rounded-lg overflow-hidden">
          {SITE_FAQ_ITEMS.map((faq) => {
            const isOpen = openFaq === faq.id;
            const buttonId = `faq-btn-${faq.id}`;
            const panelId = `faq-panel-${faq.id}`;
            return (
              <div
                key={faq.q}
                id={`faq-item-${faq.id}`}
                className="bg-white"
              >
                <button
                  id={buttonId}
                  type="button"
                  aria-expanded={isOpen}
                  aria-controls={panelId}
                  onClick={() => setOpenFaq(isOpen ? null : faq.id)}
                  className="w-full px-4 py-3.5 text-left flex items-center justify-between gap-4 text-sm font-semibold text-[#111312] hover:bg-[#F7F7F5] transition-colors cursor-pointer"
                >
                  <span>{faq.q}</span>
                  <ChevronDown
                    className={`h-4 w-4 text-[#6E7571] shrink-0 transition-transform ${
                      isOpen ? "rotate-180 text-[#14533C]" : ""
                    }`}
                  />
                </button>
                {isOpen && (
                  <div
                    id={panelId}
                    role="region"
                    aria-labelledby={buttonId}
                    className="px-4 pb-4 pt-1 text-sm text-[#4B524E] leading-relaxed"
                  >
                    {faq.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      <div>
        <Link href="/matches" className="btn-primary px-5 py-2.5 text-sm">
          Explore match offers
          <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </div>
  );
}
