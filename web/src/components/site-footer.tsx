import Link from "next/link";
import { Logo } from "@/components/logo";

export function SiteFooter() {
  return (
    <footer className="border-t border-ink/10 bg-white">
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-12 lg:flex-row lg:items-end lg:justify-between lg:px-6">
        <div>
          <Logo className="h-8 w-auto text-ink" />
          <p className="mt-4 max-w-sm text-sm leading-6 text-muted">
            Furnished apartments across Europe. AI in the background, a person when the stay needs one.
          </p>
        </div>
        <div className="flex flex-wrap gap-x-8 gap-y-3 font-mono text-[11px] uppercase tracking-[0.08em]">
          <Link href="/apartments">Apartments</Link>
          <Link href="/stay">Your stay</Link>
          <Link href="/desk">Guest care desk</Link>
          <Link href="/#owners">Owners</Link>
        </div>
      </div>
      <div className="border-t border-ink/10 px-4 py-4 text-center font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
        Sample portfolio for the guest-care prototype · Berlin, Hamburg, Vienna, Leipzig
      </div>
    </footer>
  );
}
