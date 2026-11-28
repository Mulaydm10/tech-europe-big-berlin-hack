"use client";

import Link from "next/link";
import { useState } from "react";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

const links = [
  { href: "/#owners", label: "For owners" },
  { href: "/apartments", label: "Apartments" },
  { href: "/stay", label: "Your stay" },
  { href: "/rulebook", label: "Rulebook" },
  { href: "/#about", label: "About" },
];

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  return (
    <div className="sticky top-0 z-40">
      <Link
        href="/desk"
        className="block bg-mist px-4 py-2.5 text-center font-mono text-[11px] uppercase tracking-[0.08em] text-ink hover:bg-line sm:text-xs"
      >
        Guest messages, handled. Simple ones here, the rest on the desk →
      </Link>
      <header className="border-b border-ink/10 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-4 lg:h-20 lg:px-6">
          <Link href="/" aria-label="Arbio" className="mr-auto text-ink">
            <Logo className="h-7 w-auto lg:h-8" />
          </Link>
          <nav className="hidden items-center gap-8 lg:flex" aria-label="Primary">
            {links.map((link) => (
              <Link key={link.href} href={link.href} className="text-base text-ink hover:text-muted">
                {link.label}
              </Link>
            ))}
          </nav>
          <div className="hidden items-center gap-3 lg:flex">
            <Button asChild variant="secondary">
              <Link href="/desk">Desk</Link>
            </Button>
            <Button asChild>
              <Link href="/#demo">Book a demo</Link>
            </Button>
          </div>
          <button
            type="button"
            className="font-mono text-[11px] uppercase tracking-[0.08em] lg:hidden"
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? "Close" : "Menu"}
          </button>
        </div>
        {open ? (
          <div className="border-t border-ink/10 px-4 py-4 lg:hidden">
            <div className="flex flex-col gap-4">
              {links.map((link) => (
                <Link key={link.href} href={link.href} onClick={() => setOpen(false)} className="text-lg">
                  {link.label}
                </Link>
              ))}
              <div className="flex gap-3 pt-2">
                <Button asChild variant="secondary">
                  <Link href="/desk" onClick={() => setOpen(false)}>Desk</Link>
                </Button>
                <Button asChild>
                  <Link href="/#demo" onClick={() => setOpen(false)}>Book a demo</Link>
                </Button>
              </div>
            </div>
          </div>
        ) : null}
      </header>
    </div>
  );
}
